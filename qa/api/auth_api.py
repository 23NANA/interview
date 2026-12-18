from ..core.assertions import result


class AuthApi:
  def __init__(self, client):
    self.client = client

  def login(self, account, password):
    return self.client.post("/api/auth/login", json={"account": account, "password": password})

  def me(self):
    return self.client.get("/api/auth/me")

  def logout(self):
    return self.client.post("/api/auth/logout")

  def csrf_headers(self):
    token = result(self.client.get("/api/auth/csrf"))
    return {token["headerName"]: token["token"]}
