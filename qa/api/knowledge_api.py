class KnowledgeApi:
  def __init__(self, client):
    self.client = client

  def get_knowledge_list(self):
    return self.client.get("/api/knowledgebase/list")
