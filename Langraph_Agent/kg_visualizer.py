import json
import networkx as nx
from pyvis.network import Network

# Load your JSON
with open("knowledge_graph.json", "r") as f:
    data = json.load(f)

G = nx.DiGraph()

# Add nodes (avoid clashing with PyVis "size")
for node_id, node_data in data["nodes"].items():
    attributes = node_data["attributes"].copy()
    if "size" in attributes:  # rename size attribute
        attributes["package_size"] = attributes.pop("size")

    G.add_node(
        node_id,
        label=node_data["label"],
        category=node_data["category"],
        **attributes
    )

# Add relations
for rel in data["relations"]:
    G.add_edge(
        rel["from_node"],
        rel["to_node"],
        label=rel["relation_type"],
        weight=rel["weight"]
    )

# Build PyVis network
net = Network(notebook=False, directed=True)

# Optional: set node size by category
for n, d in G.nodes(data=True):
    net.add_node(
        n,
        label=d.get("label", n),
        title=str(d),  # show attributes on hover
        size=20 if d["category"].endswith("_product") else 15,
        color="lightgreen" if "rice" in d["category"] else "lightblue"
    )

# Add edges with labels
for u, v, d in G.edges(data=True):
    net.add_edge(u, v, label=d.get("label", ""))

net.force_atlas_2based()
net.write_html("knowledge_graph.html", open_browser=True)
