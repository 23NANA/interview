from .auth_api import AuthApi


class ResumeApi:
  def __init__(self, client):
    self.client = client
    self.auth = AuthApi(client)

  def health(self):
    return self.client.get("/api/resumes/health")

  def get_resume_list(self):
    return self.client.get("/api/resumes")

  def get_resume_detail(self, resume_id):
    return self.client.get(f"/api/resumes/{resume_id}/detail")

  def upload_resume(self, files, *, with_csrf=True):
    headers = self.auth.csrf_headers() if with_csrf else {}
    return self.client.post("/api/resumes/upload", files=files, headers=headers)

  def delete_resume(self, resume_id):
    return self.client.delete(f"/api/resumes/{resume_id}", headers=self.auth.csrf_headers())
