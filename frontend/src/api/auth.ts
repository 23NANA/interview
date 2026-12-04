import request, { setCsrfToken } from './request';

export interface CurrentUser {
  id: number;
  username: string;
  email: string;
  avatarUrl?: string;
}

export interface LoginRequest {
  account: string;
  password: string;
}

export interface RegisterRequest {
  username: string;
  email: string;
  password: string;
}

export const authApi = {
  csrf: async () => {
    const csrf = await request.get<{ headerName: string; token: string }>('/api/auth/csrf');
    setCsrfToken(csrf.token);
    return csrf;
  },
  me: () => request.get<CurrentUser>('/api/auth/me'),
  login: async (data: LoginRequest) => {
    return request.post<CurrentUser>('/api/auth/login', data);
  },
  register: async (data: RegisterRequest) => {
    return request.post<CurrentUser>('/api/auth/register', data);
  },
  logout: async () => {
    return request.post<void>('/api/auth/logout');
  },
};
