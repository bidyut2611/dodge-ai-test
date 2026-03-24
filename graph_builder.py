"""
graph_builder.py - Graph operations for the O2C context graph.
Provides functions to query and traverse the graph stored in SQLite.
"""
import json
from database import execute_query, get_connection


def get_full_graph(limit=500):
    """Return the full graph data for visualization."""
    conn = get_connection(readonly=True)
    try:
        # Get nodes (limit for performance)
        nodes = conn.execute(
            "SELECT id, node_type, label, metadata FROM graph_nodes LIMIT ?",
            (limit,)
        ).fetchall()

        node_ids = set()
        node_list = []
        for n in nodes:
            node_data = {
                'id': n[0],
                'type': n[1],
                'label': n[2],
                'metadata': json.loads(n[3]) if n[3] else {}
            }
            node_list.append(node_data)
            node_ids.add(n[0])

        # Get edges only between visible nodes
        edges = conn.execute(
            "SELECT source_id, target_id, edge_type, metadata FROM graph_edges"
        ).fetchall()

        edge_list = []
        for e in edges:
            if e[0] in node_ids and e[1] in node_ids:
                edge_list.append({
                    'source': e[0],
                    'target': e[1],
                    'type': e[2],
                    'metadata': json.loads(e[3]) if e[3] else {}
                })

        return {'nodes': node_list, 'edges': edge_list}
    finally:
        conn.close()


def get_graph_summary():
    """Return a summary graph with fewer nodes for initial view."""
    conn = get_connection(readonly=True)
    try:
        # Get all customers, and a sample of each other type
        nodes = []
        node_ids = set()

        # All customers (8)
        rows = conn.execute(
            "SELECT id, node_type, label, metadata FROM graph_nodes WHERE node_type = 'Customer'"
        ).fetchall()
        for r in rows:
            nodes.append({'id': r[0], 'type': r[1], 'label': r[2],
                          'metadata': json.loads(r[3]) if r[3] else {}})
            node_ids.add(r[0])

        # All plants (44)
        rows = conn.execute(
            "SELECT id, node_type, label, metadata FROM graph_nodes WHERE node_type = 'Plant'"
        ).fetchall()
        for r in rows:
            nodes.append({'id': r[0], 'type': r[1], 'label': r[2],
                          'metadata': json.loads(r[3]) if r[3] else {}})
            node_ids.add(r[0])

        # Sample of sales orders, deliveries, billing docs (first 30 each)
        for ntype in ['SalesOrder', 'Delivery', 'BillingDocument', 'Product']:
            rows = conn.execute(
                "SELECT id, node_type, label, metadata FROM graph_nodes WHERE node_type = ? LIMIT 30",
                (ntype,)
            ).fetchall()
            for r in rows:
                nodes.append({'id': r[0], 'type': r[1], 'label': r[2],
                              'metadata': json.loads(r[3]) if r[3] else {}})
                node_ids.add(r[0])

        # Journal entries and payments (limit 20 each)
        for ntype in ['JournalEntry', 'Payment']:
            rows = conn.execute(
                "SELECT id, node_type, label, metadata FROM graph_nodes WHERE node_type = ? LIMIT 20",
                (ntype,)
            ).fetchall()
            for r in rows:
                nodes.append({'id': r[0], 'type': r[1], 'label': r[2],
                              'metadata': json.loads(r[3]) if r[3] else {}})
                node_ids.add(r[0])

        # Edges between these nodes
        edges = conn.execute(
            "SELECT source_id, target_id, edge_type, metadata FROM graph_edges"
        ).fetchall()

        edge_list = []
        for e in edges:
            if e[0] in node_ids and e[1] in node_ids:
                edge_list.append({
                    'source': e[0],
                    'target': e[1],
                    'type': e[2],
                    'metadata': json.loads(e[3]) if e[3] else {}
                })

        return {'nodes': nodes, 'edges': edge_list}
    finally:
        conn.close()


def get_node_details(node_id):
    """Get detailed info about a node and its immediate neighbors."""
    conn = get_connection(readonly=True)
    try:
        # Get the node
        node = conn.execute(
            "SELECT id, node_type, label, metadata FROM graph_nodes WHERE id = ?",
            (node_id,)
        ).fetchone()

        if not node:
            return None

        node_data = {
            'id': node[0],
            'type': node[1],
            'label': node[2],
            'metadata': json.loads(node[3]) if node[3] else {}
        }

        # Get incoming edges
        incoming = conn.execute(
            "SELECT e.source_id, e.edge_type, n.node_type, n.label "
            "FROM graph_edges e JOIN graph_nodes n ON e.source_id = n.id "
            "WHERE e.target_id = ?",
            (node_id,)
        ).fetchall()

        # Get outgoing edges
        outgoing = conn.execute(
            "SELECT e.target_id, e.edge_type, n.node_type, n.label "
            "FROM graph_edges e JOIN graph_nodes n ON e.target_id = n.id "
            "WHERE e.source_id = ?",
            (node_id,)
        ).fetchall()

        neighbors = []
        for row in incoming:
            neighbors.append({
                'id': row[0], 'edge_type': row[1],
                'direction': 'incoming', 'node_type': row[2], 'label': row[3]
            })
        for row in outgoing:
            neighbors.append({
                'id': row[0], 'edge_type': row[1],
                'direction': 'outgoing', 'node_type': row[2], 'label': row[3]
            })

        return {'node': node_data, 'neighbors': neighbors}
    finally:
        conn.close()


def expand_node(node_id):
    """Get a node and all its connected nodes + edges for graph expansion."""
    details = get_node_details(node_id)
    if not details:
        return None

    conn = get_connection(readonly=True)
    try:
        nodes = [details['node']]
        node_ids = {node_id}

        neighbor_ids = [n['id'] for n in details['neighbors']]
        if neighbor_ids:
            placeholders = ','.join(['?'] * len(neighbor_ids))
            rows = conn.execute(
                f"SELECT id, node_type, label, metadata FROM graph_nodes WHERE id IN ({placeholders})",
                neighbor_ids
            ).fetchall()
            for r in rows:
                if r[0] not in node_ids:
                    nodes.append({
                        'id': r[0], 'type': r[1], 'label': r[2],
                        'metadata': json.loads(r[3]) if r[3] else {}
                    })
                    node_ids.add(r[0])

        # Get all edges between these nodes
        all_ids = list(node_ids)
        placeholders = ','.join(['?'] * len(all_ids))
        edges = conn.execute(
            f"SELECT source_id, target_id, edge_type FROM graph_edges "
            f"WHERE source_id IN ({placeholders}) AND target_id IN ({placeholders})",
            all_ids + all_ids
        ).fetchall()

        edge_list = [{'source': e[0], 'target': e[1], 'type': e[2]} for e in edges]

        return {'nodes': nodes, 'edges': edge_list}
    finally:
        conn.close()


def trace_document_flow(doc_id):
    """Trace the full O2C flow for a given document ID.
    Works with sales orders, deliveries, or billing documents.
    """
    conn = get_connection(readonly=True)
    try:
        visited = set()
        nodes = []
        edges = []
        queue = []

        # Try to find the starting node
        for prefix in ['SO:', 'DL:', 'BD:', 'JE:', 'PM:', 'CU:', 'PR:', 'PL:']:
            test_id = f"{prefix}{doc_id}"
            row = conn.execute(
                "SELECT id FROM graph_nodes WHERE id = ?", (test_id,)
            ).fetchone()
            if row:
                queue.append(row[0])
                break

        if not queue:
            # Try direct lookup
            row = conn.execute(
                "SELECT id FROM graph_nodes WHERE id = ?", (doc_id,)
            ).fetchone()
            if row:
                queue.append(row[0])

        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            node = conn.execute(
                "SELECT id, node_type, label, metadata FROM graph_nodes WHERE id = ?",
                (current,)
            ).fetchone()
            if node:
                nodes.append({
                    'id': node[0], 'type': node[1], 'label': node[2],
                    'metadata': json.loads(node[3]) if node[3] else {}
                })

            # Follow edges in both directions
            for row in conn.execute(
                "SELECT target_id, edge_type FROM graph_edges WHERE source_id = ?", (current,)
            ).fetchall():
                edges.append({'source': current, 'target': row[0], 'type': row[1]})
                if row[0] not in visited:
                    queue.append(row[0])

            for row in conn.execute(
                "SELECT source_id, edge_type FROM graph_edges WHERE target_id = ?", (current,)
            ).fetchall():
                edges.append({'source': row[0], 'target': current, 'type': row[1]})
                if row[0] not in visited:
                    queue.append(row[0])

        return {'nodes': nodes, 'edges': edges}
    finally:
        conn.close()


def get_graph_stats():
    """Return statistics about the graph."""
    conn = get_connection(readonly=True)
    try:
        node_counts = conn.execute(
            "SELECT node_type, COUNT(*) as cnt FROM graph_nodes GROUP BY node_type ORDER BY cnt DESC"
        ).fetchall()

        edge_counts = conn.execute(
            "SELECT edge_type, COUNT(*) as cnt FROM graph_edges GROUP BY edge_type ORDER BY cnt DESC"
        ).fetchall()

        return {
            'total_nodes': sum(r[1] for r in node_counts),
            'total_edges': sum(r[1] for r in edge_counts),
            'node_types': {r[0]: r[1] for r in node_counts},
            'edge_types': {r[0]: r[1] for r in edge_counts},
        }
    finally:
        conn.close()
