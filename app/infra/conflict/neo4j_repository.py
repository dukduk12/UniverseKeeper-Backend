import os
from typing import List, Dict, Any, Optional
from neo4j import GraphDatabase
from app.domain.conflict.repository_interfaces import IConflictRepository
from app.domain.conflict.models import GraphData, VisualNode, VisualEdge

class Neo4jRepository(IConflictRepository):
    def __init__(self, uri: str = None, user: str = None, password: str = None):
        self.uri = uri or os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        self.user = user or os.environ.get("NEO4J_USERNAME", "neo4j")
        self.password = password or os.environ.get("NEO4J_PASSWORD", "test1234")
        self.driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))

    def close(self):
        self.driver.close()

    def get_existing_entities(self, work_id: Optional[int] = None) -> List[str]:
        """Queries Neo4j to get names of all existing entities."""
        query = """
        MATCH (e:Entity)
        WHERE $work_id IS NULL OR e.work_id = $work_id
        RETURN e.name AS name
        """
        with self.driver.session() as session:
            result = session.run(query, work_id=work_id)
            return [record["name"] for record in result]

    def query_graph_context(self, entity_names: List[str], work_id: Optional[int] = None) -> Dict[str, Any]:
        """Fetches node descriptions and relationships for given entity names from Neo4j."""
        if not entity_names:
            return {"entities": [], "relationships": []}
            
        entities_query = """
        MATCH (e:Entity)
        WHERE e.name IN $names AND ($work_id IS NULL OR e.work_id = $work_id)
        RETURN e.name AS name, labels(e) AS labels, e.description AS description, e.type AS type,
               e.work_id AS work_id, e.episode_id AS episode_id, e.episode_ids AS episode_ids
        """
        
        relationships_query = """
        MATCH (s:Entity)-[r:RELATED]->(t:Entity)
        WHERE (s.name IN $names OR t.name IN $names)
          AND ($work_id IS NULL OR r.work_id = $work_id)
        RETURN s.name AS source, t.name AS target, r.description AS description,
               r.work_id AS work_id, r.episode_id AS episode_id, r.episode_ids AS episode_ids
        """
        
        with self.driver.session() as session:
            ent_results = session.run(entities_query, names=entity_names, work_id=work_id)
            entities = []
            for rec in ent_results:
                entities.append({
                    "name": rec["name"],
                    "labels": rec["labels"],
                    "type": rec["type"],
                    "description": rec["description"],
                    "work_id": rec["work_id"],
                    "episode_id": rec["episode_id"],
                    "episode_ids": rec["episode_ids"] or []
                })
                
            rel_results = session.run(relationships_query, names=entity_names, work_id=work_id)
            relationships = []
            for rec in rel_results:
                relationships.append({
                    "source": rec["source"],
                    "target": rec["target"],
                    "description": rec["description"],
                    "work_id": rec["work_id"],
                    "episode_id": rec["episode_id"],
                    "episode_ids": rec["episode_ids"] or []
                })
                
        return {"entities": entities, "relationships": relationships}

    def query_subgraph(self, entity_names: List[str], work_id: Optional[int] = None) -> GraphData:
        """Fetches nodes and edges representing the related local subgraph for visualization."""
        if not entity_names:
            return GraphData()
            
        query = """
        MATCH (e:Entity)
        WHERE e.name IN $names AND ($work_id IS NULL OR e.work_id = $work_id)
        OPTIONAL MATCH (e)-[r:RELATED]-(n:Entity)
        RETURN e.name AS e_name, e.description AS e_description, e.type AS e_type,
               e.work_id AS e_work_id, e.episode_id AS e_episode_id,
               e.episode_ids AS e_episode_ids,
               n.name AS n_name, n.description AS n_description, n.type AS n_type,
               n.work_id AS n_work_id, n.episode_id AS n_episode_id,
               n.episode_ids AS n_episode_ids,
               r.description AS r_description, r.work_id AS r_work_id,
               r.episode_id AS r_episode_id, r.episode_ids AS r_episode_ids,
               startNode(r) = e AS is_outgoing
        """
        nodes_map = {}
        edges_list = []
        
        with self.driver.session() as session:
            results = session.run(query, names=entity_names, work_id=work_id)
            for rec in results:
                # Add core node
                e_name = rec["e_name"]
                if e_name and e_name not in nodes_map:
                    nodes_map[e_name] = VisualNode(
                        id=e_name,
                        label=rec["e_type"] or "Other",
                        properties={
                            "description": rec["e_description"] or "",
                            "work_id": rec["e_work_id"],
                            "episode_id": rec["e_episode_id"],
                            "episode_ids": rec["e_episode_ids"] or [],
                        }
                    )
                
                # Add neighbor node and edge if they exist
                n_name = rec["n_name"]
                if n_name:
                    if n_name not in nodes_map:
                        nodes_map[n_name] = VisualNode(
                            id=n_name,
                            label=rec["n_type"] or "Other",
                            properties={
                                "description": rec["n_description"] or "",
                                "work_id": rec["n_work_id"],
                                "episode_id": rec["n_episode_id"],
                                "episode_ids": rec["n_episode_ids"] or [],
                            }
                        )
                    
                    # Determine directed edge properties
                    is_outgoing = rec["is_outgoing"]
                    src = e_name if is_outgoing else n_name
                    tgt = n_name if is_outgoing else e_name
                    
                    # Deduplicate edge addition
                    edge_exists = any(ed.source == src and ed.target == tgt for ed in edges_list)
                    if not edge_exists:
                        edges_list.append(VisualEdge(
                            source=src,
                            target=tgt,
                            label="RELATED",
                            properties={
                                "description": rec["r_description"] or "",
                                "work_id": rec["r_work_id"],
                                "episode_id": rec["r_episode_id"],
                                "episode_ids": rec["r_episode_ids"] or [],
                            }
                        ))
                        
        return GraphData(nodes=list(nodes_map.values()), edges=edges_list)

    def delete_all(self):
        """Clears all nodes and relationships in Neo4j."""
        query = "MATCH (n) DETACH DELETE n"
        with self.driver.session() as session:
            session.run(query)
