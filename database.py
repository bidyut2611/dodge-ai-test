"""
database.py - SQLite database management for the SAP O2C graph system.
Handles connection management, schema creation, and query execution.
"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'o2c_graph.db')


def get_connection(readonly=False):
    """Get a SQLite connection."""
    if readonly:
        conn = sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True)
    else:
        conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def execute_query(sql, params=None, readonly=True):
    """Execute a SQL query and return results as list of dicts."""
    conn = get_connection(readonly=readonly)
    try:
        cursor = conn.execute(sql, params or [])
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return rows
    finally:
        conn.close()


def execute_readonly_query(sql, params=None):
    """Execute a read-only query with safety checks."""
    sql_upper = sql.strip().upper()
    # Block any non-SELECT statements
    dangerous = ['INSERT', 'UPDATE', 'DELETE', 'DROP', 'ALTER', 'CREATE', 'REPLACE', 'ATTACH', 'DETACH']
    first_word = sql_upper.split()[0] if sql_upper.split() else ''
    if first_word not in ('SELECT', 'WITH', 'EXPLAIN'):
        raise ValueError(f"Only SELECT queries are allowed. Got: {first_word}")
    for keyword in dangerous:
        # Check if dangerous keywords appear as statements (not inside strings)
        if keyword in sql_upper and first_word == keyword:
            raise ValueError(f"Dangerous SQL keyword detected: {keyword}")
    
    return execute_query(sql, params, readonly=True)


def get_schema_description():
    """Return a human-readable description of the database schema."""
    conn = get_connection(readonly=True)
    try:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        
        schema_parts = []
        for table in tables:
            name = table['name']
            columns = conn.execute(f"PRAGMA table_info('{name}')").fetchall()
            col_descs = [f"  - {col['name']} ({col['type']})" for col in columns]
            row_count = conn.execute(f"SELECT COUNT(*) as cnt FROM '{name}'").fetchone()['cnt']
            schema_parts.append(f"Table: {name} ({row_count} rows)\n" + "\n".join(col_descs))
        
        return "\n\n".join(schema_parts)
    finally:
        conn.close()


SCHEMA_SQL = """
-- Core Flow Tables
CREATE TABLE IF NOT EXISTS sales_order_headers (
    salesOrder TEXT PRIMARY KEY,
    salesOrderType TEXT,
    salesOrganization TEXT,
    distributionChannel TEXT,
    organizationDivision TEXT,
    salesGroup TEXT,
    salesOffice TEXT,
    soldToParty TEXT,
    creationDate TEXT,
    createdByUser TEXT,
    lastChangeDateTime TEXT,
    totalNetAmount REAL,
    overallDeliveryStatus TEXT,
    overallOrdReltdBillgStatus TEXT,
    overallSdDocReferenceStatus TEXT,
    transactionCurrency TEXT,
    pricingDate TEXT,
    requestedDeliveryDate TEXT,
    headerBillingBlockReason TEXT,
    deliveryBlockReason TEXT,
    incotermsClassification TEXT,
    incotermsLocation1 TEXT,
    customerPaymentTerms TEXT,
    totalCreditCheckStatus TEXT
);

CREATE TABLE IF NOT EXISTS sales_order_items (
    salesOrder TEXT,
    salesOrderItem TEXT,
    salesOrderItemCategory TEXT,
    material TEXT,
    requestedQuantity REAL,
    requestedQuantityUnit TEXT,
    transactionCurrency TEXT,
    netAmount REAL,
    materialGroup TEXT,
    productionPlant TEXT,
    storageLocation TEXT,
    salesDocumentRjcnReason TEXT,
    itemBillingBlockReason TEXT,
    PRIMARY KEY (salesOrder, salesOrderItem)
);

CREATE TABLE IF NOT EXISTS sales_order_schedule_lines (
    salesOrder TEXT,
    salesOrderItem TEXT,
    scheduleLine TEXT,
    confirmedDeliveryDate TEXT,
    orderQuantityUnit TEXT,
    confdOrderQtyByMatlAvailCheck REAL,
    PRIMARY KEY (salesOrder, salesOrderItem, scheduleLine)
);

CREATE TABLE IF NOT EXISTS outbound_delivery_headers (
    deliveryDocument TEXT PRIMARY KEY,
    actualGoodsMovementDate TEXT,
    actualGoodsMovementTime TEXT,
    creationDate TEXT,
    creationTime TEXT,
    deliveryBlockReason TEXT,
    hdrGeneralIncompletionStatus TEXT,
    headerBillingBlockReason TEXT,
    lastChangeDate TEXT,
    overallGoodsMovementStatus TEXT,
    overallPickingStatus TEXT,
    overallProofOfDeliveryStatus TEXT,
    shippingPoint TEXT
);

CREATE TABLE IF NOT EXISTS outbound_delivery_items (
    deliveryDocument TEXT,
    deliveryDocumentItem TEXT,
    actualDeliveryQuantity REAL,
    batch TEXT,
    deliveryQuantityUnit TEXT,
    itemBillingBlockReason TEXT,
    lastChangeDate TEXT,
    plant TEXT,
    referenceSdDocument TEXT,
    referenceSdDocumentItem TEXT,
    storageLocation TEXT,
    PRIMARY KEY (deliveryDocument, deliveryDocumentItem)
);

CREATE TABLE IF NOT EXISTS billing_document_headers (
    billingDocument TEXT PRIMARY KEY,
    billingDocumentType TEXT,
    creationDate TEXT,
    creationTime TEXT,
    lastChangeDateTime TEXT,
    billingDocumentDate TEXT,
    billingDocumentIsCancelled INTEGER,
    cancelledBillingDocument TEXT,
    totalNetAmount REAL,
    transactionCurrency TEXT,
    companyCode TEXT,
    fiscalYear TEXT,
    accountingDocument TEXT,
    soldToParty TEXT
);

CREATE TABLE IF NOT EXISTS billing_document_items (
    billingDocument TEXT,
    billingDocumentItem TEXT,
    material TEXT,
    billingQuantity REAL,
    billingQuantityUnit TEXT,
    netAmount REAL,
    transactionCurrency TEXT,
    referenceSdDocument TEXT,
    referenceSdDocumentItem TEXT,
    PRIMARY KEY (billingDocument, billingDocumentItem)
);

CREATE TABLE IF NOT EXISTS billing_document_cancellations (
    billingDocument TEXT PRIMARY KEY,
    billingDocumentType TEXT,
    creationDate TEXT,
    creationTime TEXT,
    lastChangeDateTime TEXT,
    billingDocumentDate TEXT,
    billingDocumentIsCancelled INTEGER,
    cancelledBillingDocument TEXT,
    totalNetAmount REAL,
    transactionCurrency TEXT,
    companyCode TEXT,
    fiscalYear TEXT,
    accountingDocument TEXT,
    soldToParty TEXT
);

CREATE TABLE IF NOT EXISTS journal_entry_items (
    companyCode TEXT,
    fiscalYear TEXT,
    accountingDocument TEXT,
    accountingDocumentItem TEXT,
    glAccount TEXT,
    referenceDocument TEXT,
    costCenter TEXT,
    profitCenter TEXT,
    transactionCurrency TEXT,
    amountInTransactionCurrency REAL,
    companyCodeCurrency TEXT,
    amountInCompanyCodeCurrency REAL,
    postingDate TEXT,
    documentDate TEXT,
    accountingDocumentType TEXT,
    assignmentReference TEXT,
    lastChangeDateTime TEXT,
    customer TEXT,
    financialAccountType TEXT,
    clearingDate TEXT,
    clearingAccountingDocument TEXT,
    clearingDocFiscalYear TEXT,
    PRIMARY KEY (companyCode, fiscalYear, accountingDocument, accountingDocumentItem)
);

CREATE TABLE IF NOT EXISTS payments (
    companyCode TEXT,
    fiscalYear TEXT,
    accountingDocument TEXT,
    accountingDocumentItem TEXT,
    clearingDate TEXT,
    clearingAccountingDocument TEXT,
    clearingDocFiscalYear TEXT,
    amountInTransactionCurrency REAL,
    transactionCurrency TEXT,
    amountInCompanyCodeCurrency REAL,
    companyCodeCurrency TEXT,
    customer TEXT,
    invoiceReference TEXT,
    invoiceReferenceFiscalYear TEXT,
    salesDocument TEXT,
    salesDocumentItem TEXT,
    postingDate TEXT,
    documentDate TEXT,
    assignmentReference TEXT,
    glAccount TEXT,
    financialAccountType TEXT,
    profitCenter TEXT,
    costCenter TEXT,
    PRIMARY KEY (companyCode, fiscalYear, accountingDocument, accountingDocumentItem)
);

-- Supporting Entity Tables
CREATE TABLE IF NOT EXISTS business_partners (
    businessPartner TEXT PRIMARY KEY,
    customer TEXT,
    businessPartnerCategory TEXT,
    businessPartnerFullName TEXT,
    businessPartnerGrouping TEXT,
    businessPartnerName TEXT,
    correspondenceLanguage TEXT,
    createdByUser TEXT,
    creationDate TEXT,
    creationTime TEXT,
    firstName TEXT,
    formOfAddress TEXT,
    industry TEXT,
    lastChangeDate TEXT,
    lastName TEXT,
    organizationBpName1 TEXT,
    organizationBpName2 TEXT,
    businessPartnerIsBlocked INTEGER,
    isMarkedForArchiving INTEGER
);

CREATE TABLE IF NOT EXISTS business_partner_addresses (
    businessPartner TEXT,
    addressId TEXT,
    validityStartDate TEXT,
    validityEndDate TEXT,
    addressUuid TEXT,
    addressTimeZone TEXT,
    cityName TEXT,
    country TEXT,
    poBox TEXT,
    poBoxDeviatingCityName TEXT,
    poBoxDeviatingCountry TEXT,
    poBoxDeviatingRegion TEXT,
    poBoxIsWithoutNumber INTEGER,
    poBoxLobbyName TEXT,
    poBoxPostalCode TEXT,
    postalCode TEXT,
    region TEXT,
    streetName TEXT,
    taxJurisdiction TEXT,
    transportZone TEXT,
    PRIMARY KEY (businessPartner, addressId)
);

CREATE TABLE IF NOT EXISTS customer_company_assignments (
    customer TEXT,
    companyCode TEXT,
    accountingClerk TEXT,
    accountingClerkFaxNumber TEXT,
    accountingClerkInternetAddress TEXT,
    accountingClerkPhoneNumber TEXT,
    alternativePayerAccount TEXT,
    paymentBlockingReason TEXT,
    paymentMethodsList TEXT,
    paymentTerms TEXT,
    reconciliationAccount TEXT,
    deletionIndicator INTEGER,
    customerAccountGroup TEXT,
    PRIMARY KEY (customer, companyCode)
);

CREATE TABLE IF NOT EXISTS customer_sales_area_assignments (
    customer TEXT,
    salesOrganization TEXT,
    distributionChannel TEXT,
    division TEXT,
    billingIsBlockedForCustomer TEXT,
    completeDeliveryIsDefined INTEGER,
    creditControlArea TEXT,
    currency TEXT,
    customerPaymentTerms TEXT,
    deliveryPriority TEXT,
    incotermsClassification TEXT,
    incotermsLocation1 TEXT,
    salesGroup TEXT,
    salesOffice TEXT,
    shippingCondition TEXT,
    slsUnlmtdOvrdelivIsAllwd INTEGER,
    supplyingPlant TEXT,
    salesDistrict TEXT,
    exchangeRateType TEXT,
    PRIMARY KEY (customer, salesOrganization, distributionChannel, division)
);

CREATE TABLE IF NOT EXISTS products (
    product TEXT PRIMARY KEY,
    productType TEXT,
    crossPlantStatus TEXT,
    crossPlantStatusValidityDate TEXT,
    creationDate TEXT,
    createdByUser TEXT,
    lastChangeDate TEXT,
    lastChangeDateTime TEXT,
    isMarkedForDeletion INTEGER,
    productOldId TEXT,
    grossWeight REAL,
    weightUnit TEXT,
    netWeight REAL,
    productGroup TEXT,
    baseUnit TEXT,
    division TEXT,
    industrySector TEXT
);

CREATE TABLE IF NOT EXISTS product_descriptions (
    product TEXT,
    language TEXT,
    productDescription TEXT,
    PRIMARY KEY (product, language)
);

CREATE TABLE IF NOT EXISTS product_plants (
    product TEXT,
    plant TEXT,
    countryOfOrigin TEXT,
    regionOfOrigin TEXT,
    productionInvtryManagedLoc TEXT,
    availabilityCheckType TEXT,
    fiscalYearVariant TEXT,
    profitCenter TEXT,
    mrpType TEXT,
    PRIMARY KEY (product, plant)
);

CREATE TABLE IF NOT EXISTS product_storage_locations (
    product TEXT,
    plant TEXT,
    storageLocation TEXT,
    physicalInventoryBlockInd TEXT,
    dateOfLastPostedCntUnRstrcdStk TEXT,
    PRIMARY KEY (product, plant, storageLocation)
);

CREATE TABLE IF NOT EXISTS plants (
    plant TEXT PRIMARY KEY,
    plantName TEXT,
    valuationArea TEXT,
    plantCustomer TEXT,
    plantSupplier TEXT,
    factoryCalendar TEXT,
    defaultPurchasingOrganization TEXT,
    salesOrganization TEXT,
    addressId TEXT,
    plantCategory TEXT,
    distributionChannel TEXT,
    division TEXT,
    language TEXT,
    isMarkedForArchiving INTEGER
);

-- Graph Tables
CREATE TABLE IF NOT EXISTS graph_nodes (
    id TEXT PRIMARY KEY,
    node_type TEXT NOT NULL,
    label TEXT,
    metadata TEXT  -- JSON string with node properties
);

CREATE TABLE IF NOT EXISTS graph_edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_type TEXT NOT NULL,
    metadata TEXT,  -- JSON string
    UNIQUE(source_id, target_id, edge_type)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_sales_order_items_order ON sales_order_items(salesOrder);
CREATE INDEX IF NOT EXISTS idx_sales_order_items_material ON sales_order_items(material);
CREATE INDEX IF NOT EXISTS idx_delivery_items_ref ON outbound_delivery_items(referenceSdDocument);
CREATE INDEX IF NOT EXISTS idx_delivery_items_doc ON outbound_delivery_items(deliveryDocument);
CREATE INDEX IF NOT EXISTS idx_delivery_items_plant ON outbound_delivery_items(plant);
CREATE INDEX IF NOT EXISTS idx_billing_items_ref ON billing_document_items(referenceSdDocument);
CREATE INDEX IF NOT EXISTS idx_billing_items_doc ON billing_document_items(billingDocument);
CREATE INDEX IF NOT EXISTS idx_billing_items_material ON billing_document_items(material);
CREATE INDEX IF NOT EXISTS idx_billing_headers_acct ON billing_document_headers(accountingDocument);
CREATE INDEX IF NOT EXISTS idx_billing_headers_sold ON billing_document_headers(soldToParty);
CREATE INDEX IF NOT EXISTS idx_journal_ref ON journal_entry_items(referenceDocument);
CREATE INDEX IF NOT EXISTS idx_journal_clearing ON journal_entry_items(clearingAccountingDocument);
CREATE INDEX IF NOT EXISTS idx_payments_clearing ON payments(clearingAccountingDocument);
CREATE INDEX IF NOT EXISTS idx_payments_customer ON payments(customer);
CREATE INDEX IF NOT EXISTS idx_sales_headers_sold ON sales_order_headers(soldToParty);
CREATE INDEX IF NOT EXISTS idx_graph_edges_source ON graph_edges(source_id);
CREATE INDEX IF NOT EXISTS idx_graph_edges_target ON graph_edges(target_id);
CREATE INDEX IF NOT EXISTS idx_graph_nodes_type ON graph_nodes(node_type);
"""
