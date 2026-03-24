"""
app.py - Flask backend for the SAP O2C Graph Query System.
Serves the frontend and provides REST API endpoints.
"""
import os
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv

load_dotenv()

from database import get_schema_description
from graph_builder import (
    get_full_graph, get_graph_summary, get_node_details,
    expand_node, trace_document_flow, get_graph_stats
)
from llm_service import LLMService

app = Flask(__name__, static_folder='static', static_url_path='/static')
CORS(app)

# Initialize LLM service
llm_service = LLMService()


# --- Frontend ---
@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


# --- Graph API ---
@app.route('/api/graph')
def api_graph():
    """Return graph data for visualization."""
    view = request.args.get('view', 'summary')
    if view == 'full':
        data = get_full_graph(limit=800)
    else:
        data = get_graph_summary()
    return jsonify(data)


@app.route('/api/graph/node/<path:node_id>')
def api_node_details(node_id):
    """Return details for a specific node."""
    details = get_node_details(node_id)
    if not details:
        return jsonify({'error': 'Node not found'}), 404
    return jsonify(details)


@app.route('/api/graph/expand/<path:node_id>')
def api_expand_node(node_id):
    """Return expanded subgraph around a node."""
    data = expand_node(node_id)
    if not data:
        return jsonify({'error': 'Node not found'}), 404
    return jsonify(data)


@app.route('/api/graph/trace/<doc_id>')
def api_trace_flow(doc_id):
    """Trace the full O2C flow for a document."""
    data = trace_document_flow(doc_id)
    return jsonify(data)


@app.route('/api/graph/stats')
def api_graph_stats():
    """Return graph statistics."""
    return jsonify(get_graph_stats())


# --- Chat API ---
@app.route('/api/chat', methods=['POST'])
def api_chat():
    """Process a natural language query."""
    data = request.get_json()
    if not data or 'message' not in data:
        return jsonify({'error': 'Message is required'}), 400
    
    message = data['message'].strip()
    if not message:
        return jsonify({'error': 'Empty message'}), 400

    result = llm_service.query(message)
    return jsonify(result)


@app.route('/api/chat/clear', methods=['POST'])
def api_clear_chat():
    """Clear conversation history."""
    llm_service.clear_history()
    return jsonify({'status': 'ok'})


# --- Schema API ---
@app.route('/api/schema')
def api_schema():
    """Return the database schema description."""
    schema = get_schema_description()
    return jsonify({'schema': schema})


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)
