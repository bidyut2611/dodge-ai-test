"""
ingest.py - Data ingestion pipeline.
Reads JSONL files from the SAP O2C dataset, loads them into SQLite,
and builds graph_nodes + graph_edges tables.
"""
import json
import os
import sqlite3
import glob
from database import DB_PATH, SCHEMA_SQL

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'sap-order-to-cash-dataset', 'sap-o2c-data')

# Map folder names to table names
FOLDER_TO_TABLE = {
    'sales_order_headers': 'sales_order_headers',
    'sales_order_items': 'sales_order_items',
    'sales_order_schedule_lines': 'sales_order_schedule_lines',
    'outbound_delivery_headers': 'outbound_delivery_headers',
    'outbound_delivery_items': 'outbound_delivery_items',
    'billing_document_headers': 'billing_document_headers',
    'billing_document_items': 'billing_document_items',
    'billing_document_cancellations': 'billing_document_cancellations',
    'journal_entry_items_accounts_receivable': 'journal_entry_items',
    'payments_accounts_receivable': 'payments',
    'business_partners': 'business_partners',
    'business_partner_addresses': 'business_partner_addresses',
    'customer_company_assignments': 'customer_company_assignments',
    'customer_sales_area_assignments': 'customer_sales_area_assignments',
    'products': 'products',
    'product_descriptions': 'product_descriptions',
    'product_plants': 'product_plants',
    'product_storage_locations': 'product_storage_locations',
    'plants': 'plants',
}


def flatten_value(v):
    """Flatten nested objects (like time objects) to strings."""
    if isinstance(v, dict):
        return json.dumps(v)
    if isinstance(v, bool):
        return int(v)
    return v


def load_jsonl_folder(conn, folder_name, table_name):
    """Load all JSONL files from a folder into a table."""
    folder_path = os.path.join(DATA_DIR, folder_name)
    if not os.path.exists(folder_path):
        print(f"  WARNING: Folder {folder_name} not found, skipping.")
        return 0

    jsonl_files = glob.glob(os.path.join(folder_path, '*.jsonl'))
    total = 0

    for filepath in jsonl_files:
        with open(filepath, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                # Flatten nested values
                record = {k: flatten_value(v) for k, v in record.items()}

                # Get table columns from DB
                cursor = conn.execute(f"PRAGMA table_info('{table_name}')")
                table_cols = {row[1] for row in cursor.fetchall()}

                # Only insert columns that exist in the table
                filtered = {k: v for k, v in record.items() if k in table_cols}
                if not filtered:
                    continue

                cols = list(filtered.keys())
                placeholders = ', '.join(['?'] * len(cols))
                col_names = ', '.join(cols)
                values = [filtered[c] for c in cols]

                try:
                    conn.execute(
                        f"INSERT OR IGNORE INTO {table_name} ({col_names}) VALUES ({placeholders})",
                        values
                    )
                    total += 1
                except sqlite3.IntegrityError:
                    pass

    conn.commit()
    return total


def build_graph(conn):
    """Build graph_nodes and graph_edges from the relational data."""
    print("\n=== Building Graph ===")

    # Clear existing graph
    conn.execute("DELETE FROM graph_edges")
    conn.execute("DELETE FROM graph_nodes")
    conn.commit()

    node_count = 0
    edge_count = 0

    # --- NODES ---

    # 1. Sales Orders
    rows = conn.execute("SELECT * FROM sales_order_headers").fetchall()
    for r in rows:
        cols = [desc[0] for desc in conn.execute("SELECT * FROM sales_order_headers LIMIT 0").description]
        record = dict(zip(cols, r))
        node_id = f"SO:{record['salesOrder']}"
        meta = json.dumps({
            'salesOrder': record['salesOrder'],
            'type': record.get('salesOrderType', ''),
            'soldToParty': record.get('soldToParty', ''),
            'totalNetAmount': record.get('totalNetAmount', 0),
            'currency': record.get('transactionCurrency', ''),
            'creationDate': record.get('creationDate', ''),
            'deliveryStatus': record.get('overallDeliveryStatus', ''),
        })
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'SalesOrder', f"SO {record['salesOrder']}", meta)
        )
        node_count += 1

    # 2. Deliveries
    rows = conn.execute("SELECT * FROM outbound_delivery_headers").fetchall()
    cols = [desc[0] for desc in conn.execute("SELECT * FROM outbound_delivery_headers LIMIT 0").description]
    for r in rows:
        record = dict(zip(cols, r))
        node_id = f"DL:{record['deliveryDocument']}"
        meta = json.dumps({
            'deliveryDocument': record['deliveryDocument'],
            'creationDate': record.get('creationDate', ''),
            'goodsMovementStatus': record.get('overallGoodsMovementStatus', ''),
            'pickingStatus': record.get('overallPickingStatus', ''),
            'shippingPoint': record.get('shippingPoint', ''),
        })
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'Delivery', f"DL {record['deliveryDocument']}", meta)
        )
        node_count += 1

    # 3. Billing Documents
    rows = conn.execute("SELECT * FROM billing_document_headers").fetchall()
    cols = [desc[0] for desc in conn.execute("SELECT * FROM billing_document_headers LIMIT 0").description]
    for r in rows:
        record = dict(zip(cols, r))
        node_id = f"BD:{record['billingDocument']}"
        meta = json.dumps({
            'billingDocument': record['billingDocument'],
            'type': record.get('billingDocumentType', ''),
            'totalNetAmount': record.get('totalNetAmount', 0),
            'currency': record.get('transactionCurrency', ''),
            'creationDate': record.get('creationDate', ''),
            'isCancelled': bool(record.get('billingDocumentIsCancelled', 0)),
            'accountingDocument': record.get('accountingDocument', ''),
            'soldToParty': record.get('soldToParty', ''),
        })
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'BillingDocument', f"BD {record['billingDocument']}", meta)
        )
        node_count += 1

    # 4. Journal Entries (unique accounting documents)
    rows = conn.execute(
        "SELECT DISTINCT accountingDocument, companyCode, fiscalYear, postingDate, "
        "accountingDocumentType, customer FROM journal_entry_items"
    ).fetchall()
    for r in rows:
        node_id = f"JE:{r[0]}"
        meta = json.dumps({
            'accountingDocument': r[0],
            'companyCode': r[1],
            'fiscalYear': r[2],
            'postingDate': r[3],
            'documentType': r[4],
            'customer': r[5],
        })
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'JournalEntry', f"JE {r[0]}", meta)
        )
        node_count += 1

    # 5. Payments (unique clearing documents)
    rows = conn.execute(
        "SELECT DISTINCT clearingAccountingDocument, clearingDocFiscalYear, customer, "
        "clearingDate, amountInTransactionCurrency, transactionCurrency "
        "FROM payments WHERE clearingAccountingDocument IS NOT NULL AND clearingAccountingDocument != ''"
    ).fetchall()
    for r in rows:
        node_id = f"PM:{r[0]}"
        meta = json.dumps({
            'clearingDocument': r[0],
            'fiscalYear': r[1],
            'customer': r[2],
            'clearingDate': r[3],
            'amount': r[4],
            'currency': r[5],
        })
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'Payment', f"PM {r[0]}", meta)
        )
        node_count += 1

    # 6. Customers (Business Partners)
    rows = conn.execute("SELECT * FROM business_partners").fetchall()
    cols = [desc[0] for desc in conn.execute("SELECT * FROM business_partners LIMIT 0").description]
    for r in rows:
        record = dict(zip(cols, r))
        node_id = f"CU:{record['businessPartner']}"
        meta = json.dumps({
            'businessPartner': record['businessPartner'],
            'customer': record.get('customer', ''),
            'name': record.get('businessPartnerFullName', ''),
            'category': record.get('businessPartnerCategory', ''),
            'creationDate': record.get('creationDate', ''),
        })
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'Customer', record.get('businessPartnerName', f"Customer {record['businessPartner']}"), meta)
        )
        node_count += 1

    # 7. Products
    rows = conn.execute(
        "SELECT p.product, p.productType, p.productGroup, p.baseUnit, "
        "COALESCE(pd.productDescription, p.product) as description "
        "FROM products p LEFT JOIN product_descriptions pd ON p.product = pd.product AND pd.language = 'EN'"
    ).fetchall()
    for r in rows:
        node_id = f"PR:{r[0]}"
        meta = json.dumps({
            'product': r[0],
            'type': r[1],
            'group': r[2],
            'baseUnit': r[3],
            'description': r[4],
        })
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'Product', r[4] or f"Product {r[0]}", meta)
        )
        node_count += 1

    # 8. Plants
    rows = conn.execute("SELECT plant, plantName FROM plants").fetchall()
    for r in rows:
        node_id = f"PL:{r[0]}"
        meta = json.dumps({'plant': r[0], 'name': r[1]})
        conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, node_type, label, metadata) VALUES (?,?,?,?)",
            (node_id, 'Plant', r[1] or f"Plant {r[0]}", meta)
        )
        node_count += 1

    conn.commit()
    print(f"  Created {node_count} nodes")

    # --- EDGES ---

    # 1. Customer → places → SalesOrder
    rows = conn.execute(
        "SELECT DISTINCT soldToParty, salesOrder FROM sales_order_headers "
        "WHERE soldToParty IS NOT NULL AND soldToParty != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"CU:{r[0]}", f"SO:{r[1]}", "places_order")
            )
            edge_count += 1
        except:
            pass

    # 2. SalesOrder → contains_item → Product (via sales_order_items)
    rows = conn.execute(
        "SELECT DISTINCT salesOrder, material FROM sales_order_items "
        "WHERE material IS NOT NULL AND material != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"SO:{r[0]}", f"PR:{r[1]}", "contains_product")
            )
            edge_count += 1
        except:
            pass

    # 3. SalesOrder → fulfilled_by → Delivery (via delivery_items.referenceSdDocument)
    rows = conn.execute(
        "SELECT DISTINCT referenceSdDocument, deliveryDocument FROM outbound_delivery_items "
        "WHERE referenceSdDocument IS NOT NULL AND referenceSdDocument != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"SO:{r[0]}", f"DL:{r[1]}", "fulfilled_by")
            )
            edge_count += 1
        except:
            pass

    # 4. Delivery → ships_from → Plant (via delivery_items.plant)
    rows = conn.execute(
        "SELECT DISTINCT deliveryDocument, plant FROM outbound_delivery_items "
        "WHERE plant IS NOT NULL AND plant != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"DL:{r[0]}", f"PL:{r[1]}", "ships_from")
            )
            edge_count += 1
        except:
            pass

    # 5. Delivery → billed_in → BillingDocument (via billing_document_items.referenceSdDocument = delivery)
    rows = conn.execute(
        "SELECT DISTINCT bdi.referenceSdDocument, bdi.billingDocument "
        "FROM billing_document_items bdi "
        "WHERE bdi.referenceSdDocument IS NOT NULL AND bdi.referenceSdDocument != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"DL:{r[0]}", f"BD:{r[1]}", "billed_in")
            )
            edge_count += 1
        except:
            pass

    # 6. BillingDocument → contains_product → Product (via billing_document_items)
    rows = conn.execute(
        "SELECT DISTINCT billingDocument, material FROM billing_document_items "
        "WHERE material IS NOT NULL AND material != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"BD:{r[0]}", f"PR:{r[1]}", "bills_product")
            )
            edge_count += 1
        except:
            pass

    # 7. BillingDocument → generates → JournalEntry
    rows = conn.execute(
        "SELECT DISTINCT billingDocument, accountingDocument FROM billing_document_headers "
        "WHERE accountingDocument IS NOT NULL AND accountingDocument != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"BD:{r[0]}", f"JE:{r[1]}", "generates_entry")
            )
            edge_count += 1
        except:
            pass

    # 8. BillingDocument → sold_to → Customer
    rows = conn.execute(
        "SELECT DISTINCT billingDocument, soldToParty FROM billing_document_headers "
        "WHERE soldToParty IS NOT NULL AND soldToParty != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"BD:{r[0]}", f"CU:{r[1]}", "sold_to")
            )
            edge_count += 1
        except:
            pass

    # 9. JournalEntry → cleared_by → Payment
    rows = conn.execute(
        "SELECT DISTINCT accountingDocument, clearingAccountingDocument "
        "FROM journal_entry_items "
        "WHERE clearingAccountingDocument IS NOT NULL AND clearingAccountingDocument != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"JE:{r[0]}", f"PM:{r[1]}", "cleared_by")
            )
            edge_count += 1
        except:
            pass

    # 10. SalesOrder → produced_at → Plant (via sales_order_items.productionPlant)
    rows = conn.execute(
        "SELECT DISTINCT salesOrder, productionPlant FROM sales_order_items "
        "WHERE productionPlant IS NOT NULL AND productionPlant != ''"
    ).fetchall()
    for r in rows:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO graph_edges (source_id, target_id, edge_type) VALUES (?,?,?)",
                (f"SO:{r[0]}", f"PL:{r[1]}", "produced_at")
            )
            edge_count += 1
        except:
            pass

    conn.commit()
    print(f"  Created {edge_count} edges")
    return node_count, edge_count


def main():
    """Run the full ingestion pipeline."""
    # Remove existing DB
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"Removed existing database: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")

    # Create schema
    print("Creating schema...")
    conn.executescript(SCHEMA_SQL)
    print("Schema created.\n")

    # Load data
    print("=== Loading Data ===")
    total_rows = 0
    for folder, table in FOLDER_TO_TABLE.items():
        count = load_jsonl_folder(conn, folder, table)
        print(f"  {folder} → {table}: {count} rows")
        total_rows += count

    print(f"\nTotal rows loaded: {total_rows}")

    # Build graph
    node_count, edge_count = build_graph(conn)

    # Print summary
    print(f"\n=== Summary ===")
    print(f"Database: {DB_PATH}")
    print(f"Total data rows: {total_rows}")
    print(f"Graph nodes: {node_count}")
    print(f"Graph edges: {edge_count}")

    conn.close()


if __name__ == '__main__':
    main()
