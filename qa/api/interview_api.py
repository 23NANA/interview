from .auth_api import AuthApi


class InterviewApi:
  root = "/api/interview/sessions"

  def __init__(self, client):
    self.client = client
    self.auth = AuthApi(client)

  def sessions(self):
    return self.client.get(self.root)

  def create(self, resume_id, text, count=3):
    return self.client.post(self.root, headers=self.auth.csrf_headers(), json={
      "resumeId": resume_id, "resumeText": text, "questionCount": count,
      "skillId": "java-backend", "difficulty": "junior", "llmProvider": "dashscope",
    })

  def question(self, sid):
    return self.client.get(f"{self.root}/{sid}/question")

  def answer(self, sid, index, answer):
    return self.client.post(f"{self.root}/{sid}/answers", headers=self.auth.csrf_headers(),
                            json={"questionIndex": index, "answer": answer})

  def details(self, sid):
    return self.client.get(f"{self.root}/{sid}/details")

  def export(self, sid):
    return self.client.get(f"{self.root}/{sid}/export")

  def delete(self, sid):
    return self.client.delete(f"{self.root}/{sid}", headers=self.auth.csrf_headers())
