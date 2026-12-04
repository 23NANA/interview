import { FormEvent, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, BrainCircuit, CheckCircle2, LockKeyhole, Mail, User } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { getErrorMessage } from '../api/request';

export default function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const { user, login, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  if (user) {
    return <Navigate to="/history" replace />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login({ account: username, password });
      } else {
        await register({ username, email, password });
      }
      const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname;
      navigate(from || '/history', { replace: true });
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen grid lg:grid-cols-[1.1fr_0.9fr] bg-slate-950">
      <section className="hidden lg:flex relative overflow-hidden p-14 flex-col justify-between text-white">
        <div className="absolute inset-0 bg-gradient-to-br from-indigo-600 via-violet-700 to-slate-950" />
        <div className="absolute -top-32 -right-24 w-96 h-96 rounded-full bg-cyan-400/20 blur-3xl" />
        <div className="absolute -bottom-32 left-10 w-96 h-96 rounded-full bg-fuchsia-400/20 blur-3xl" />
        <div className="relative flex items-center gap-3">
          <div className="w-11 h-11 rounded-2xl bg-white/15 border border-white/20 flex items-center justify-center">
            <BrainCircuit className="w-6 h-6" />
          </div>
          <div>
            <p className="font-display font-bold text-xl">AI Interview</p>
            <p className="text-xs text-indigo-100">让每一次练习都有积累</p>
          </div>
        </div>
        <div className="relative max-w-xl">
          <p className="text-sm font-semibold text-cyan-200 tracking-[0.2em] mb-5">YOUR CAREER COPILOT</p>
          <h1 className="text-5xl font-bold leading-tight mb-6">从简历洞察，到面试表达，持续看见自己的进步。</h1>
          <div className="space-y-4 text-indigo-100">
            {['个人简历与面试记录安全归档', 'AI 针对性提问与多维评估', '专属知识库辅助系统化准备'].map(item => (
              <div className="flex items-center gap-3" key={item}>
                <CheckCircle2 className="w-5 h-5 text-cyan-300" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>
        <p className="relative text-sm text-indigo-200/70">你的数据仅对当前账号可见</p>
      </section>

      <section className="bg-slate-50 dark:bg-slate-900 flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-md">
          <div className="lg:hidden flex items-center gap-3 mb-10">
            <BrainCircuit className="w-8 h-8 text-primary-600" />
            <span className="font-bold text-xl dark:text-white">AI Interview</span>
          </div>
          <p className="text-sm text-primary-600 dark:text-primary-400 font-semibold mb-3">
            {mode === 'login' ? '欢迎回来' : '创建个人空间'}
          </p>
          <h2 className="text-3xl font-bold text-slate-900 dark:text-white mb-2">
            {mode === 'login' ? '登录你的账号' : '开始你的面试进阶之旅'}
          </h2>
          <p className="text-slate-500 dark:text-slate-400 mb-8">
            {mode === 'login' ? '查看属于你的简历分析与面试记录。' : '注册后，你的数据会与其他用户完全隔离。'}
          </p>

          <form className="space-y-5" onSubmit={submit}>
            <label className="block">
              <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
                {mode === 'login' ? '用户名或邮箱' : '用户名'}
              </span>
              <div className="relative mt-2">
                <User className="absolute left-4 top-3.5 w-5 h-5 text-slate-400" />
                <input required minLength={3} value={username} onChange={event => setUsername(event.target.value)}
                  className="dark-input w-full rounded-xl py-3 pl-12 pr-4 outline-none" placeholder="请输入账号" />
              </div>
            </label>
            {mode === 'register' && (
              <label className="block">
                <span className="text-sm font-medium text-slate-700 dark:text-slate-300">邮箱</span>
                <div className="relative mt-2">
                  <Mail className="absolute left-4 top-3.5 w-5 h-5 text-slate-400" />
                  <input required type="email" value={email} onChange={event => setEmail(event.target.value)}
                    className="dark-input w-full rounded-xl py-3 pl-12 pr-4 outline-none" placeholder="name@example.com" />
                </div>
              </label>
            )}
            <label className="block">
              <span className="text-sm font-medium text-slate-700 dark:text-slate-300">密码</span>
              <div className="relative mt-2">
                <LockKeyhole className="absolute left-4 top-3.5 w-5 h-5 text-slate-400" />
                <input required minLength={8} type="password" value={password} onChange={event => setPassword(event.target.value)}
                  className="dark-input w-full rounded-xl py-3 pl-12 pr-4 outline-none" placeholder="至少 8 个字符" />
              </div>
            </label>
            {error && <p className="text-sm text-red-600 bg-red-50 dark:bg-red-950/30 rounded-xl px-4 py-3">{error}</p>}
            <button disabled={submitting} className="btn-primary w-full rounded-xl py-3.5 flex items-center justify-center gap-2 disabled:opacity-60">
              {submitting ? '请稍候...' : mode === 'login' ? '登录' : '注册并登录'}
              {!submitting && <ArrowRight className="w-5 h-5" />}
            </button>
          </form>
          <p className="text-center text-sm text-slate-500 dark:text-slate-400 mt-7">
            {mode === 'login' ? '还没有账号？' : '已经有账号？'}{' '}
            <Link className="text-primary-600 dark:text-primary-400 font-semibold hover:underline"
              to={mode === 'login' ? '/register' : '/login'}>
              {mode === 'login' ? '立即注册' : '返回登录'}
            </Link>
          </p>
        </div>
      </section>
    </div>
  );
}
