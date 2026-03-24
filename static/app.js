/**
 * app.js - Frontend logic for SAP O2C Context Graph
 * Handles D3.js graph visualization and chat interface.
 */

// --- Constants & Config ---
const API_BASE = '/api';

const NODE_COLORS = {
    'SalesOrder': 'var(--node-sales-order)',
    'Delivery': 'var(--node-delivery)',
    'BillingDocument': 'var(--node-billing)',
    'JournalEntry': 'var(--node-journal)',
    'Payment': 'var(--node-payment)',
    'Customer': 'var(--node-customer)',
    'Product': 'var(--node-product)',
    'Plant': 'var(--node-plant)',
    'default': '#94a3b8'
};

const NODE_SIZES = {
    'Customer': 16,
    'Plant': 16,
    'Product': 14,
    'SalesOrder': 12,
    'Delivery': 12,
    'BillingDocument': 12,
    'JournalEntry': 10,
    'Payment': 10,
    'default': 10
};

// --- State ---
let graphData = { nodes: [], edges: [] };
let simulation;
let svg, g, link, node, labels;
let zoom;
let width, height;
let selectedNodeId = null;

// --- Initialization ---
document.addEventListener('DOMContentLoaded', () => {
    initUI();
    initGraph();
    loadGraphStats();
    loadSummaryGraph();
});

function initUI() {
    // Buttons
    document.getElementById('btn-reset-graph').addEventListener('click', loadSummaryGraph);
    document.getElementById('btn-fullscreen').addEventListener('click', toggleFullscreen);
    document.getElementById('btn-zoom-in').addEventListener('click', () => zoomBy(1.5));
    document.getElementById('btn-zoom-out').addEventListener('click', () => zoomBy(0.75));
    document.getElementById('btn-fit').addEventListener('click', fitGraph);
    document.getElementById('btn-close-detail').addEventListener('click', closeDetailPanel);
    
    // Node Actions
    document.getElementById('btn-expand-node').addEventListener('click', () => {
        if (selectedNodeId) expandNode(selectedNodeId);
    });
    document.getElementById('btn-trace-flow').addEventListener('click', () => {
        if (selectedNodeId) {
            // Extract pure ID without prefix
            const docId = selectedNodeId.split(':').pop();
            traceFlow(docId);
        }
    });

    // Chat
    const chatInput = document.getElementById('chat-input');
    const btnSend = document.getElementById('btn-send');
    
    chatInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendChatMessage();
        }
    });
    
    btnSend.addEventListener('click', sendChatMessage);
    document.getElementById('btn-clear-chat').addEventListener('click', clearChat);
    
    // Suggested queries
    document.querySelectorAll('.suggested-query').forEach(btn => {
        btn.addEventListener('click', (e) => {
            chatInput.value = e.target.getAttribute('data-query');
            sendChatMessage();
        });
    });

    // Generate Legend
    const legendEl = document.getElementById('legend');
    Object.keys(NODE_COLORS).forEach(type => {
        if (type === 'default') return;
        const item = document.createElement('div');
        item.className = 'legend-item';
        item.innerHTML = `<div class="legend-dot" style="background:${NODE_COLORS[type]}"></div>${type}`;
        legendEl.appendChild(item);
    });
}

function initGraph() {
    const container = document.getElementById('graph-container');
    width = container.clientWidth;
    height = container.clientHeight;

    svg = d3.select('#graph-svg');
    
    // Zoom setup
    zoom = d3.zoom()
        .scaleExtent([0.1, 4])
        .on('zoom', (e) => g.attr('transform', e.transform));
    
    svg.call(zoom);
    g = svg.append('g');

    // Arrow marker for directed edges
    svg.append('defs').append('marker')
        .attr('id', 'arrow')
        .attr('viewBox', '0 -5 10 10')
        .attr('refX', 20)
        .attr('refY', 0)
        .attr('markerWidth', 6)
        .attr('markerHeight', 6)
        .attr('orient', 'auto')
        .append('path')
        .attr('fill', 'rgba(100, 116, 139, 0.5)')
        .attr('d', 'M0,-4L10,0L0,4');

    // Arrow for highlighted edges
    svg.append('defs').append('marker')
        .attr('id', 'arrow-highlight')
        .attr('viewBox', '0 -5 10 10')
        .attr('refX', 20)
        .attr('refY', 0)
        .attr('markerWidth', 6)
        .attr('markerHeight', 6)
        .attr('orient', 'auto')
        .append('path')
        .attr('fill', 'rgba(99, 102, 241, 0.8)')
        .attr('d', 'M0,-4L10,0L0,4');

    // Init Simulation
    simulation = d3.forceSimulation()
        .force('link', d3.forceLink().id(d => d.id).distance(60))
        .force('charge', d3.forceManyBody().strength(-150))
        .force('center', d3.forceCenter(width / 2, height / 2))
        .force('collide', d3.forceCollide().radius(d => (NODE_SIZES[d.type] || NODE_SIZES.default) + 10));

    // Handle window resize
    window.addEventListener('resize', () => {
        width = container.clientWidth;
        height = container.clientHeight;
        simulation.force('center', d3.forceCenter(width / 2, height / 2));
        simulation.alpha(0.3).restart();
    });
}

// --- Graph Data Loading --- //

async function loadGraphStats() {
    try {
        const res = await fetch(`${API_BASE}/graph/stats`);
        const data = await res.json();
        document.getElementById('stat-nodes').textContent = data.total_nodes.toLocaleString();
        document.getElementById('stat-edges').textContent = data.total_edges.toLocaleString();
    } catch (e) {
        console.error('Failed to load stats', e);
    }
}

async function loadSummaryGraph() {
    showLoading();
    try {
        const res = await fetch(`${API_BASE}/graph?view=summary`);
        const data = await res.json();
        renderGraph(data);
    } catch (e) {
        console.error('Failed to load summary graph', e);
    }
    hideLoading();
}

async function expandNode(nodeId) {
    showLoading();
    try {
        const res = await fetch(`${API_BASE}/graph/expand/${encodeURIComponent(nodeId)}`);
        const data = await res.json();
        mergeGraphData(data);
    } catch (e) {
        console.error('Failed to expand node', e);
    }
    hideLoading();
}

async function traceFlow(docId) {
    showLoading();
    try {
        const res = await fetch(`${API_BASE}/graph/trace/${encodeURIComponent(docId)}`);
        const data = await res.json();
        
        if (data.nodes.length === 0) {
            appendMessage('assistant', `Could not find a flow for document: ${docId}`);
            hideLoading();
            return;
        }
        
        // Render just this subgraph
        renderGraph(data);
        
        // Inform user
        appendMessage('assistant', `Showing flow for ${docId} (${data.nodes.length} nodes). Nodes are highlighted in the graph.`);
        
        // Highlight all these nodes
        setTimeout(() => {
            const ids = new Set(data.nodes.map(n => n.id));
            highlightGraph(ids);
        }, 500);

    } catch (e) {
        console.error('Failed to trace flow', e);
    }
    hideLoading();
}

// --- Graph Rendering --- //

function mergeGraphData(newData) {
    // Add new nodes
    const existingNodeIds = new Set(graphData.nodes.map(n => n.id));
    const nodesToAdd = newData.nodes.filter(n => !existingNodeIds.has(n.id));
    
    // Add new edges
    const existingEdgeKeys = new Set(graphData.edges.map(e => `${e.source.id || e.source}-${e.target.id || e.target}-${e.type}`));
    const edgesToAdd = newData.edges.filter(e => {
        const key = `${e.source.id || e.source}-${e.target.id || e.target}-${e.type}`;
        return !existingEdgeKeys.has(key);
    });

    graphData.nodes = [...graphData.nodes, ...nodesToAdd];
    graphData.edges = [...graphData.edges, ...edgesToAdd];
    
    updateSimulation();
}

function renderGraph(data) {
    // Create new objects for D3 to prevent mutating original data
    graphData = {
        nodes: data.nodes.map(d => Object.assign({}, d)),
        edges: data.edges.map(d => Object.assign({}, d))
    };
    updateSimulation();
}

function updateSimulation() {
    g.selectAll('*').remove();

    // Draw Links
    link = g.append('g')
        .attr('stroke-opacity', 0.6)
        .selectAll('line')
        .data(graphData.edges)
        .join('line')
        .attr('class', 'edge-line')
        .attr('id', d => `edge-${d.source.id || d.source}-${d.target.id || d.target}`)
        .attr('marker-end', 'url(#arrow)');

    // Draw Nodes
    const nodeGroup = g.append('g')
        .selectAll('g')
        .data(graphData.nodes)
        .join('g')
        .attr('class', 'node-group')
        .attr('id', d => `node-${d.id.replace(/:/g, '-')}`)
        .call(drag(simulation));

    nodeGroup.append('circle')
        .attr('class', 'node-circle')
        .attr('r', d => NODE_SIZES[d.type] || NODE_SIZES.default)
        .attr('fill', d => NODE_COLORS[d.type] || NODE_COLORS.default)
        .on('click', (event, d) => showNodeDetails(d))
        .on('mouseover', function(event, d) { d3.select(this).attr('r', (NODE_SIZES[d.type] || NODE_SIZES.default) + 3); })
        .on('mouseout', function(event, d) { d3.select(this).attr('r', NODE_SIZES[d.type] || NODE_SIZES.default); });

    // Node Labels
    nodeGroup.append('text')
        .attr('class', 'node-label')
        .attr('dy', d => (NODE_SIZES[d.type] || NODE_SIZES.default) + 12)
        .text(d => d.label);

    node = nodeGroup;

    simulation.nodes(graphData.nodes).on('tick', ticked);
    simulation.force('link').links(graphData.edges);
    simulation.alpha(1).restart();
}

function ticked() {
    link
        .attr('x1', d => d.source.x)
        .attr('y1', d => d.source.y)
        .attr('x2', d => d.target.x)
        .attr('y2', d => d.target.y);

    node.attr('transform', d => `translate(${d.x},${d.y})`);
}

function drag(simulation) {
    function dragstarted(event) {
        if (!event.active) simulation.alphaTarget(0.3).restart();
        event.subject.fx = event.subject.x;
        event.subject.fy = event.subject.y;
    }
    function dragged(event) {
        event.subject.fx = event.x;
        event.subject.fy = event.y;
    }
    function dragended(event) {
        if (!event.active) simulation.alphaTarget(0);
        event.subject.fx = null;
        event.subject.fy = null;
    }
    return d3.drag()
        .on('start', dragstarted)
        .on('drag', dragged)
        .on('end', dragended);
}

// --- Graph Controls --- //

function zoomBy(factor) {
    svg.transition().duration(300).call(zoom.scaleBy, factor);
}

function fitGraph() {
    const bounds = g.node().getBBox();
    if (bounds.width === 0) return;
    
    const cw = svg.node().clientWidth;
    const ch = svg.node().clientHeight;
    
    const scale = Math.min(cw / bounds.width, ch / bounds.height) * 0.8;
    const tx = cw / 2 - (bounds.x + bounds.width / 2) * scale;
    const ty = ch / 2 - (bounds.y + bounds.height / 2) * scale;
    
    svg.transition().duration(500).call(zoom.transform, d3.zoomIdentity.translate(tx, ty).scale(scale));
}

function toggleFullscreen() {
    const panel = document.getElementById('graph-panel');
    panel.classList.toggle('fullscreen');
    
    // Trigger resize to fix D3 center
    setTimeout(() => window.dispatchEvent(new Event('resize')), 100);
}

function highlightGraph(nodeIdSet) {
    if (!nodeIdSet || nodeIdSet.size === 0) {
        // Reset highlights
        d3.selectAll('.node-circle').classed('highlighted', false).style('opacity', 1);
        d3.selectAll('.edge-line').classed('highlighted', false).style('opacity', 1).attr('marker-end', 'url(#arrow)');
        d3.selectAll('.node-label').style('opacity', 1);
        return;
    }

    // Dim all
    d3.selectAll('.node-circle').classed('highlighted', false).style('opacity', 0.2);
    d3.selectAll('.edge-line').classed('highlighted', false).style('opacity', 0.1).attr('marker-end', 'url(#arrow)');
    d3.selectAll('.node-label').style('opacity', 0.2);

    // Highlight selected nodes
    nodeIdSet.forEach(id => {
        const safeId = id.replace(/:/g, '-');
        d3.select(`#node-${safeId} .node-circle`).classed('highlighted', true).style('opacity', 1);
        d3.select(`#node-${safeId} .node-label`).style('opacity', 1);
    });

    // Highlight edges between selected nodes
    graphData.edges.forEach(e => {
        const src = e.source.id || e.source;
        const tgt = e.target.id || e.target;
        if (nodeIdSet.has(src) && nodeIdSet.has(tgt)) {
            // Re-select element because ID might be complex
            d3.selectAll('.edge-line').filter(function(d) {
                return (d.source.id || d.source) === src && (d.target.id || d.target) === tgt;
            })
            .classed('highlighted', true)
            .style('opacity', 1)
            .attr('marker-end', 'url(#arrow-highlight)');
        }
    });
}

// --- Node Details --- //

async function showNodeDetails(nodeData) {
    selectedNodeId = nodeData.id;
    const panel = document.getElementById('node-detail-panel');
    const title = document.getElementById('detail-title');
    const body = document.getElementById('detail-body');
    
    title.textContent = `${nodeData.type}: ${nodeData.label}`;
    body.innerHTML = '<div class="loading-dots"><span></span><span></span><span></span></div>';
    
    panel.classList.add('visible');
    highlightGraph(new Set([nodeData.id]));

    try {
        const res = await fetch(`${API_BASE}/graph/node/${encodeURIComponent(nodeData.id)}`);
        const details = await res.json();
        
        let html = '<div class="detail-section-title">Properties</div>';
        
        const meta = details.node.metadata;
        for (const [key, value] of Object.entries(meta)) {
            const displayVal = typeof value === 'boolean' ? (value ? 'Yes' : 'No') : 
                               value === '' || value === null ? '-' : value;
            html += `<div class="detail-row"><span class="detail-key">${key}</span><span class="detail-value">${displayVal}</span></div>`;
        }

        if (details.neighbors && details.neighbors.length > 0) {
            html += '<div class="detail-section-title" style="margin-top: 20px;">Connections</div>';
            
            // Group by direction
            const incoming = details.neighbors.filter(n => n.direction === 'incoming');
            const outgoing = details.neighbors.filter(n => n.direction === 'outgoing');
            
            if (incoming.length > 0) {
                html += '<div style="font-size: 10px; color: var(--text-muted); margin: 8px 0 4px;">Incoming (←)</div>';
                incoming.forEach(n => html += createNeighborEl(n));
            }
            
            if (outgoing.length > 0) {
                html += '<div style="font-size: 10px; color: var(--text-muted); margin: 8px 0 4px;">Outgoing (→)</div>';
                outgoing.forEach(n => html += createNeighborEl(n));
            }
        } else {
            html += '<div class="detail-section-title" style="margin-top: 20px;">Connections</div>';
            html += '<div style="color:var(--text-muted);font-size:11px;">No connections found.</div>';
        }

        body.innerHTML = html;
        
        // Add click events to neighbors
        document.querySelectorAll('.neighbor-item').forEach(el => {
            el.addEventListener('click', () => {
                const id = el.getAttribute('data-id');
                const node = graphData.nodes.find(n => n.id === id);
                if (node) showNodeDetails(node);
                else {
                    // Node not in graph, expand it first
                    expandNode(selectedNodeId).then(() => {
                        const n = graphData.nodes.find(nx => nx.id === id);
                        if (n) showNodeDetails(n);
                    });
                }
            });
        });

    } catch (e) {
        body.innerHTML = `<div style="color:var(--error)">Failed to load details</div>`;
    }
}

function createNeighborEl(n) {
    const color = NODE_COLORS[n.node_type] || NODE_COLORS.default;
    return `
        <div class="neighbor-item" data-id="${n.id}">
            <div class="neighbor-dot" style="background:${color}"></div>
            <div class="neighbor-label">${n.label}</div>
            <div class="neighbor-edge">${n.edge_type}</div>
        </div>
    `;
}

function closeDetailPanel() {
    document.getElementById('node-detail-panel').classList.remove('visible');
    selectedNodeId = null;
    highlightGraph(new Set()); // Clear highlights
}

// --- Chat Interface --- //

async function sendChatMessage() {
    const input = document.getElementById('chat-input');
    const message = input.value.trim();
    if (!message) return;

    const btnSend = document.getElementById('btn-send');
    
    // Disable input
    input.value = '';
    input.disabled = true;
    btnSend.disabled = true;

    // Add user message
    appendMessage('user', message);
    
    // Add loading message
    const loadingId = appendMessage('assistant', '<div class="loading-dots"><span></span><span></span><span></span></div>');
    scrollToBottom();

    try {
        const res = await fetch(`${API_BASE}/chat`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message })
        });
        
        const data = await res.json();
        
        // Update loading message
        const msgEl = document.getElementById(loadingId);
        
        if (data.error) {
            msgEl.querySelector('.message-content').innerHTML = `
                <p style="color:var(--error)">Error: ${data.error}</p>
                ${data.error === 'no_api_key' ? '<p style="font-size: 11px; margin-top: 8px;">Please restart the server with GEMINI_API_KEY environment variable set.</p>' : ''}
            `;
            return;
        }

        let html = '';
        
        // Use regex to strip [NODE:...] markers from display text
        const cleanAnswer = data.answer.replace(/\[NODE:(\w+):(\w+)\]/g, '');
        html += `<p>${cleanAnswer}</p>`;

        if (data.sql) {
            html += `
                <div class="sql-block">
                    <div class="sql-header" onclick="this.nextElementSibling.classList.toggle('visible')">
                        <span>Generated SQL (click to view)</span>
                        <span>▼</span>
                    </div>
                    <div class="sql-content">${data.sql}</div>
                </div>
            `;
        }

        if (data.results && data.results.length > 0) {
            const keys = Object.keys(data.results[0]);
            let tableHtml = '<div class="results-table"><table><thead><tr>';
            keys.forEach(k => tableHtml += `<th>${k}</th>`);
            tableHtml += '</tr></thead><tbody>';
            
            data.results.forEach(row => {
                tableHtml += '<tr>';
                keys.forEach(k => {
                    let val = row[k];
                    if (val === null || val === '') val = '<span style="color:#64748b;font-style:italic">null</span>';
                    tableHtml += `<td>${val}</td>`;
                });
                tableHtml += '</tr>';
            });
            tableHtml += '</tbody></table></div>';
            
            // Wrap in collapsible just like SQL if many rows
            html += `
                <div class="sql-block" style="margin-top: 8px; background: transparent;">
                    <div class="sql-header" onclick="this.nextElementSibling.classList.toggle('visible')">
                        <span>Data Results (${data.results.length} rows)</span>
                        <span>▼</span>
                    </div>
                    <div class="sql-content visible" style="padding: 0; background: transparent;">
                        ${tableHtml}
                    </div>
                </div>
            `;
        }

        msgEl.querySelector('.message-content').innerHTML = html;

        // Handle node highlighting
        if (data.node_refs && data.node_refs.length > 0) {
            const ids = new Set(data.node_refs.map(r => `${r.type}:${r.id}`));
            
            // Check if nodes exist in current graph, if not suggest expanding/loading summary
            const currentNodes = new Set(graphData.nodes.map(n => n.id));
            const missingNodes = Array.from(ids).filter(id => !currentNodes.has(id));
            
            if (missingNodes.length > 0) {
                // If there's just one missing node (like tracing a specific document), trace it automatically
                if (missingNodes.length === 1 && ids.size === 1) {
                    const docId = missingNodes[0].split(':').pop();
                    const actionBtn = document.createElement('button');
                    actionBtn.className = 'btn-action';
                    actionBtn.style.marginTop = '12px';
                    actionBtn.textContent = 'View this item in Graph';
                    actionBtn.onclick = () => traceFlow(docId);
                    msgEl.querySelector('.message-content').appendChild(actionBtn);
                } else {
                    const actionBtn = document.createElement('button');
                    actionBtn.className = 'btn-action';
                    actionBtn.style.marginTop = '12px';
                    actionBtn.textContent = 'Load full graph to view items';
                    actionBtn.onclick = () => {
                        actionBtn.disabled = true;
                        actionBtn.textContent = 'Loading graph...';
                        showLoading();
                        fetch(`${API_BASE}/graph?view=full`)
                            .then(res => res.json())
                            .then(fullData => {
                                renderGraph(fullData);
                                setTimeout(() => {
                                    highlightGraph(ids);
                                    actionBtn.textContent = 'Full graph loaded';
                                    hideLoading();
                                }, 500);
                            })
                            .catch(e => {
                                console.error(e);
                                actionBtn.textContent = 'Error loading graph';
                                actionBtn.disabled = false;
                                hideLoading();
                            });
                    };
                    msgEl.querySelector('.message-content').appendChild(actionBtn);
                }
            } else {
                // All nodes exist, highlight immediately
                highlightGraph(ids);
            }
        }

    } catch (e) {
        const msgEl = document.getElementById(loadingId);
        msgEl.querySelector('.message-content').innerHTML = `<p style="color:var(--error)">Network error: Could not reach server.</p>`;
    } finally {
        input.disabled = false;
        btnSend.disabled = false;
        input.focus();
        scrollToBottom();
    }
}

async function clearChat() {
    try {
        await fetch(`${API_BASE}/chat/clear`, { method: 'POST' });
        const msgs = document.getElementById('chat-messages');
        // Keep only the first welcome message
        while (msgs.children.length > 1) {
            msgs.removeChild(msgs.lastChild);
        }
        highlightGraph(new Set()); // Reset highlights
    } catch (e) {
        console.error('Failed to clear chat', e);
    }
}

function appendMessage(role, content) {
    const container = document.getElementById('chat-messages');
    const msgId = `msg-${Date.now()}`;
    
    const div = document.createElement('div');
    div.className = `message ${role}-message`;
    div.id = msgId;
    
    const avatar = role === 'user' ? '👤' : '🤖';
    
    div.innerHTML = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-content">${role === 'user' ? `<p>${content}</p>` : content}</div>
    `;
    
    container.appendChild(div);
    return msgId;
}

function scrollToBottom() {
    const container = document.getElementById('chat-messages');
    container.scrollTop = container.scrollHeight;
}

// --- Utils --- //
function showLoading() {
    document.body.style.cursor = 'wait';
}

function hideLoading() {
    document.body.style.cursor = 'default';
}
