import { useState, useEffect, useRef, useCallback } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Clock, PhoneOff, AlertCircle, Bot, Mic, ArrowLeft, SendHorizonal } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import AudioRecorder from '../components/AudioRecorder';
import InterviewPageHeader from '../components/InterviewPageHeader';
import RealtimeSubtitle from '../components/RealtimeSubtitle';
import { skillApi, type SkillDTO } from '../api/skill';
import { getTemplateName } from '../utils/voiceInterview';
import {
  voiceInterviewApi,
  connectWebSocket,
  VoiceInterviewWebSocket,
  type WebSocketMessage,
  type InterviewMessage,
} from '../api/voiceInterview';

function resolveWebSocketUrl(serverUrl: string | undefined, sessionId: number): string {
  const fallbackPath = `/ws/voice-interview/${sessionId}`;
  const pageProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const fallback = `${pageProtocol}//${window.location.host}${fallbackPath}`;
  if (!serverUrl) return fallback;

  try {
    const parsed = new URL(serverUrl, window.location.origin);
    if (parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1') {
      parsed.protocol = pageProtocol;
      parsed.host = window.location.host;
    }
    return parsed.toString();
  } catch {
    return fallback;
  }
}

function restoreMessages(history: InterviewMessage[]) {
  return history.flatMap(msg => {
    const items: { role: 'user' | 'ai'; text: string; id: string }[] = [];
    if (msg.userRecognizedText?.trim()) {
      items.push({ role: 'user', text: msg.userRecognizedText.trim(), id: 'user-' + msg.id });
    }
    if (msg.aiGeneratedText?.trim()) {
      items.push({ role: 'ai', text: msg.aiGeneratedText.trim(), id: 'ai-' + msg.id });
    }
    return items;
  });
}

export default function VoiceInterviewPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const entryState = (location.state as {
    voiceConfig?: {
      skillId: string;
      difficulty?: string;
      customJdText?: string;
      techEnabled: boolean;
      projectEnabled: boolean;
      hrEnabled: boolean;
      plannedDuration: number;
      resumeId?: number;
      llmProvider?: string;
    };
    voiceSessionId?: number;
  } | null) || {};
  const presetVoiceConfig = entryState.voiceConfig;
  const resumeSessionId = entryState.voiceSessionId;
  const queryParams = new URLSearchParams(location.search);
  const urlSkillId = queryParams.get('skillId') || undefined;
  const effectiveSkillId = presetVoiceConfig?.skillId ?? urlSkillId ?? 'java-backend';

  const [isRecording, setIsRecording] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [currentPhase, setCurrentPhase] = useState('INTRO');
  const [connectionStatus, setConnectionStatus] = useState<'disconnected' | 'connecting' | 'connected'>('disconnected');

  const [userText, setUserText] = useState('');
  const [aiText, setAiText] = useState('');
  const [messages, setMessages] = useState<{ role: 'user' | 'ai'; text: string; id: string }[]>([]);
  const [isAiSpeaking, setIsAiSpeaking] = useState(false);
  const [aiAudio, setAiAudio] = useState('');
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resumedSkill, setResumedSkill] = useState<string>();
  const [templateName, setTemplateName] = useState<string>('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [skills, setSkills] = useState<SkillDTO[]>([]);

  // Refs
  const timerRef = useRef<NodeJS.Timeout | null>(null);
  const wsRef = useRef<VoiceInterviewWebSocket | null>(null);
  const audioPlayerRef = useRef<HTMLAudioElement>(null);
  const mounted = useRef(false);
  const manualDraft = useRef(false);
  const pendingAnswer = useRef<string | null>(null);
  const [leaving, setLeaving] = useState(false);
  const autoStartRef = useRef(false);
  const endedByUserRef = useRef(false);
  const isAiSpeakingRef = useRef(false);
  const lastAiCommittedTextRef = useRef('');
  // Chunked audio playback refs
  const audioContextRef = useRef<AudioContext | null>(null);
  const chunkQueueRef = useRef<AudioBuffer[]>([]);
  const isChunkPlayingRef = useRef(false);
  const chunkPlaybackSourceRef = useRef<AudioBufferSourceNode | null>(null);
  const drainCheckRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // Ref to track latest aiText for async callbacks (avoids stale closure)
  const aiTextRef = useRef('');
  useEffect(() => { aiTextRef.current = aiText; }, [aiText]);

  const setAiSpeaking = useCallback((value: boolean) => {
    isAiSpeakingRef.current = value;
    setIsAiSpeaking(value);
  }, []);

  const commitAiMessage = useCallback((rawText: string) => {
    const normalized = (rawText || '').trim();
    if (!normalized || normalized === lastAiCommittedTextRef.current) {
      return;
    }
    setMessages(prev => {
      const last = prev[prev.length - 1];
      if (last?.role === 'ai' && last.text.trim() === normalized) {
        return prev;
      }
      return [
        ...prev,
        { role: 'ai', text: normalized, id: `ai-${Date.now()}-${Math.random().toString(36).slice(2, 8)}` }
      ];
    });
    lastAiCommittedTextRef.current = normalized;
    setAiText(prev => prev?.trim() === normalized ? '' : prev);
  }, []);

  // --- Chunked audio playback via AudioContext ---
  const getAudioContext = useCallback(() => {
    if (!audioContextRef.current || audioContextRef.current.state === 'closed') {
      audioContextRef.current = new AudioContext({ sampleRate: 24000 });
    }
    return audioContextRef.current;
  }, []);

  const playNextChunk = useCallback(() => {
    if (chunkQueueRef.current.length === 0) {
      isChunkPlayingRef.current = false;
      return;
    }
    isChunkPlayingRef.current = true;
    const ctx = getAudioContext();
    if (ctx.state === 'suspended') {
      ctx.resume();
    }
    const buffer = chunkQueueRef.current.shift()!;
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);
    chunkPlaybackSourceRef.current = source;
    source.onended = () => {
      chunkPlaybackSourceRef.current = null;
      playNextChunk();
    };
    source.start(0);
  }, [getAudioContext]);

  const handleAudioChunk = useCallback((base64Wav: string, _index: number, isLast: boolean) => {
    try {
      const binaryStr = atob(base64Wav);
      const bytes = new Uint8Array(binaryStr.length);
      for (let i = 0; i < binaryStr.length; i++) {
        bytes[i] = binaryStr.charCodeAt(i);
      }
      const pcmOffset = 44;
      const pcmData = new Int16Array(bytes.buffer, pcmOffset, (bytes.length - pcmOffset) / 2);
      const float32 = new Float32Array(pcmData.length);
      for (let i = 0; i < pcmData.length; i++) {
        float32[i] = pcmData[i] / 32768.0;
      }

      const ctx = getAudioContext();
      const audioBuffer = ctx.createBuffer(1, float32.length, 24000);
      audioBuffer.getChannelData(0).set(float32);

      chunkQueueRef.current.push(audioBuffer);
      if (!isChunkPlayingRef.current) {
        playNextChunk();
      }

      setAiSpeaking(true);

      if (isLast) {
        const startedAt = Date.now();
        const MAX_DRAIN_WAIT_MS = 30_000;
        if (drainCheckRef.current) {
          clearInterval(drainCheckRef.current);
        }
        drainCheckRef.current = setInterval(() => {
          if (chunkQueueRef.current.length === 0 && !isChunkPlayingRef.current) {
            clearInterval(drainCheckRef.current!);
            drainCheckRef.current = null;
            setAiSpeaking(false);
            setIsSubmitting(false);
            commitAiMessage(aiTextRef.current.trim());
            setAiText('');
          } else if (Date.now() - startedAt > MAX_DRAIN_WAIT_MS) {
            clearInterval(drainCheckRef.current!);
            drainCheckRef.current = null;
            setAiSpeaking(false);
            setIsSubmitting(false);
            commitAiMessage(aiTextRef.current);
            chunkQueueRef.current = [];
            chunkPlaybackSourceRef.current?.stop();
          }
        }, 100);
      }
    } catch (e) {
      if (isLast) {
        setAiSpeaking(false);
        setIsSubmitting(false);
        commitAiMessage(aiTextRef.current);
      }
      setError('音频播放失败，请查看文字问题。');
    }
  }, [getAudioContext, playNextChunk, commitAiMessage, setAiSpeaking]);

  // Load skills for template name display
  useEffect(() => {
    skillApi.listSkills().then(setSkills).catch(console.error);
  }, []);

  // Derive template name from skills
  useEffect(() => {
    if (skills.length > 0 && effectiveSkillId) {
      setTemplateName(getTemplateName(resumedSkill || effectiveSkillId, skills));
    }
  }, [skills, effectiveSkillId, resumedSkill]);

  // 仅在离开页面时断开，避免首次设置 sessionId 时误关新连接。
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (timerRef.current) {
        clearInterval(timerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.disconnect();
      }
      chunkPlaybackSourceRef.current?.stop();
      audioContextRef.current?.close();
      if (drainCheckRef.current) {
        clearInterval(drainCheckRef.current);
        drainCheckRef.current = null;
      }
      // 由后端按连接身份延迟暂停，避免关闭旧页面误暂停新窗口。
    };
  }, []);

  // Start interview timer
  useEffect(() => {
    if (sessionId && connectionStatus === 'connected') {
      startTimer();
    } else if (timerRef.current) {
      clearInterval(timerRef.current);
    }

    return () => {
      if (timerRef.current) {
        clearInterval(timerRef.current);
      }
    };
  }, [sessionId, connectionStatus]);

  // Auto-play audio when aiAudio changes
  useEffect(() => {
    if (aiAudio && audioPlayerRef.current) {
      const playPromise = audioPlayerRef.current.play();
      if (playPromise !== undefined) {
        const player = audioPlayerRef.current;
        playPromise.catch(() => {
          if (!mounted.current || player !== audioPlayerRef.current) return;
          setError('浏览器未能播放语音，问题已保留在对话记录中。');
          commitAiMessage(aiTextRef.current);
          setAiAudio('');
          setAiSpeaking(false);
          setIsSubmitting(false);
        });
      }
    }
  }, [aiAudio, setAiSpeaking, commitAiMessage]);

  const startTimer = () => {
    timerRef.current = setInterval(() => {
      setCurrentTime((prev) => prev + 1);
    }, 1000);
  };

  const formatTime = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  };

  const getPhaseLabel = (phase: string) => {
    const phaseMap: Record<string, string> = {
      INTRO: '自我介绍',
      TECH: '技术问题',
      PROJECT: '项目深挖',
      HR: 'HR问题',
    };
    return phaseMap[phase] || phase;
  };

  // 手动提交回答
  const handleSubmitAnswer = useCallback(() => {
    if (!wsRef.current || !wsRef.current.isConnected()) {
      return;
    }
    if (!userText.trim() || isAiSpeakingRef.current || isSubmitting) {
      return;
    }
    if (pendingAnswer.current || leaving) return;
    const text = userText.trim();
    if (!wsRef.current.sendControl('submit', { text })) {
      setError('尚未发送，连接恢复后请重新提交。');
      return;
    }
    setError(null);
    setIsRecording(false);
    pendingAnswer.current = text;
    setIsSubmitting(true);
  }, [userText, isSubmitting, leaving]);

  const createWebSocketHandlers = useCallback((id: number) => {
    let welcomed = false;
    return {
    onOpen: () => {
      setError(null);
      setConnectionStatus('connected');
      if (welcomed) {
        const current = wsRef.current;
        voiceInterviewApi.getMessages(id).then(history => {
          if (!mounted.current || current !== wsRef.current) return;
          setMessages(restoreMessages(history));
          const last = history[history.length - 1];
          if (last?.phase) setCurrentPhase(last.phase);
          if (pendingAnswer.current && history[history.length - 1]?.userRecognizedText === pendingAnswer.current) {
            setUserText('');
            manualDraft.current = false;
          }
          pendingAnswer.current = null;
          setIsSubmitting(false);
        }).catch(() => {
          pendingAnswer.current = null;
          setIsSubmitting(false);
          setError('历史记录同步失败，请核对上一轮回答。');
        });
      }
      welcomed = true;
    },
    onMessage: (msg: WebSocketMessage) => {
      if (msg.type === 'error') {
        pendingAnswer.current = null;
        setIsSubmitting(false);
        setIsRecording(false);
        setAiText('');
        setError(msg.message);
      }
      if (msg.type !== 'control' || msg.action === 'welcome') return;
      if (msg.action === 'phase' && msg.phase) {
        setCurrentPhase(msg.phase);
        return;
      }
      if (msg.action === 'text_only') {
        commitAiMessage(aiTextRef.current);
        setAiSpeaking(false);
        setIsSubmitting(false);
      }
      if (msg.action === 'pause_timeout') {
        endedByUserRef.current = true;
        setIsRecording(false);
      }
      if (msg.message) setError(msg.message);
    },
    onSubtitle: (text: string, isFinal: boolean) => {
      // 手动提交模式下，isFinal=true 由 triggerLlmResponse 触发（提交用户消息到历史）
      if (isFinal && text.trim()) {
        pendingAnswer.current = null;
        manualDraft.current = false;
        lastAiCommittedTextRef.current = '';
        setMessages(prev => {
          const last = prev[prev.length - 1];
          if (last?.role === 'user' && last.text.trim() === text.trim()) {
            return prev;
          }
          return [
            ...prev,
            { role: 'user', text: text.trim(), id: `user-${Date.now()}-${Math.random().toString(36).slice(2, 8)}` }
          ];
        });
        setUserText('');
      } else if (!manualDraft.current && !pendingAnswer.current) {
        setUserText(text.slice(0, 4000));
      }
    },
    onAudioResponse: (audioData: string, text: string) => {
      const hasAudio = !!(audioData && audioData.length > 0);
      aiTextRef.current = text;
      setAiText(text);
      if (hasAudio) {
        setIsRecording(false);
        setAiAudio(audioData);
        setAiSpeaking(true);
      }
    },
    onClose: (event: CloseEvent, retrying: boolean) => {
      setIsRecording(false);
      setAiAudio('');
      setAiText('');
      setAiSpeaking(false);
      if (drainCheckRef.current) clearInterval(drainCheckRef.current);
      chunkQueueRef.current = [];
      chunkPlaybackSourceRef.current?.stop();
      isChunkPlayingRef.current = false;
      setConnectionStatus(retrying ? 'connecting' : 'disconnected');
      if (retrying) {
        setError('连接中断，正在自动重连。未提交的回答将保留。');
      } else {
        setIsSubmitting(false);
        pendingAnswer.current = null;
        if (endedByUserRef.current) return;
        if (event.code === 1000 || event.code === 1008) endedByUserRef.current = true;
        if (mounted.current) {
          setError(event.code === 1000 ? '此会话已在其他窗口打开。' : '连接已关闭，请回到面试记录继续。');
        }
      }
    },
    onError: () => {
      setError('语音连接异常，正在检查网络。');
    },
    onAudioChunk: (data: string, index: number, isLast: boolean) => {
      setIsRecording(false);
      handleAudioChunk(data, index, isLast);
    },
    };
  }, [commitAiMessage, handleAudioChunk, setAiSpeaking]);

  const connectWithHandlers = useCallback((id: number, url: string) => {
    if (!mounted.current) {
      voiceInterviewApi.pauseSession(id).catch(() => {});
      return;
    }
    wsRef.current?.disconnect();
    wsRef.current = connectWebSocket(id, url, createWebSocketHandlers(id));
  }, [createWebSocketHandlers]);

  const handlePhaseConfig = useCallback(async (config: {
    skillId: string;
    difficulty?: string;
    customJdText?: string;
    techEnabled: boolean;
    projectEnabled: boolean;
    hrEnabled: boolean;
    plannedDuration: number;
    resumeId?: number;
    llmProvider?: string;
  }) => {
    setError(null);
    setConnectionStatus('connecting');

    try {
      const session = await voiceInterviewApi.createSession({
        skillId: config.skillId,
        difficulty: config.difficulty,
        customJdText: config.customJdText,
        introEnabled: false,
        techEnabled: config.techEnabled,
        projectEnabled: config.projectEnabled,
        hrEnabled: config.hrEnabled,
        plannedDuration: config.plannedDuration,
        resumeId: config.resumeId,
        llmProvider: config.llmProvider,
      });

      // 刷新当前页面时恢复原会话，避免重复创建以及再次生成开场。
      if (mounted.current) {
        navigate(location.pathname + location.search, {
          replace: true, state: { voiceSessionId: session.sessionId },
        });
      }
      setSessionId(session.sessionId);
      setCurrentPhase(session.currentPhase);

      const wsUrl = resolveWebSocketUrl(session.webSocketUrl, session.sessionId);
      connectWithHandlers(session.sessionId, wsUrl);
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : '创建面试会话失败，请重试';
      setError(errorMessage);
      setConnectionStatus('disconnected');
    }
  }, [connectWithHandlers, navigate, location.pathname, location.search]);

  const handleResumeSession = useCallback(async (id: number) => {
    setError(null);
    setConnectionStatus('connecting');

    try {
      const current = await voiceInterviewApi.getSession(id);
      if (current.status === 'COMPLETED') {
        navigate('/voice-interview/' + id + '/evaluation', { replace: true });
        return;
      }
      if (!mounted.current) return;
      setResumedSkill(current.roleType);
      const history = await voiceInterviewApi.getMessages(id);
      if (!mounted.current) return;
      const session = current.status === 'PAUSED' ? await voiceInterviewApi.resumeSession(id) : current;
      setSessionId(session.sessionId);
      setCurrentPhase(session.currentPhase);
      setMessages(restoreMessages(history));

      const wsUrl = resolveWebSocketUrl(session.webSocketUrl, session.sessionId);
      connectWithHandlers(session.sessionId, wsUrl);
    } catch (error) {
      setError(error instanceof Error ? error.message : '恢复会话失败');
      setConnectionStatus('disconnected');
    }
  }, [connectWithHandlers, navigate]);

  // Auto-start: 新建 or 恢复
  useEffect(() => {
    if (autoStartRef.current) return;

    if (presetVoiceConfig) {
      autoStartRef.current = true;
      handlePhaseConfig({
        skillId: presetVoiceConfig.skillId,
        difficulty: presetVoiceConfig.difficulty,
        customJdText: presetVoiceConfig.customJdText,
        techEnabled: presetVoiceConfig.techEnabled,
        projectEnabled: presetVoiceConfig.projectEnabled,
        hrEnabled: presetVoiceConfig.hrEnabled,
        plannedDuration: presetVoiceConfig.plannedDuration,
        resumeId: presetVoiceConfig.resumeId,
        llmProvider: presetVoiceConfig.llmProvider,
      });
    } else if (resumeSessionId) {
      autoStartRef.current = true;
      handleResumeSession(resumeSessionId);
    }
  }, [handlePhaseConfig, handleResumeSession, presetVoiceConfig, resumeSessionId]);

  const handleAudioData = (audioData: string) => {
    if (!isAiSpeakingRef.current && !pendingAnswer.current && !manualDraft.current) {
      wsRef.current?.sendAudio(audioData);
    }
  };

  const recordingChanged = useCallback((enabled: boolean) => {
    if (enabled) {
      setError(null);
      manualDraft.current = false;
    }
    setIsRecording(enabled);
  }, []);

  const finish = async (end: boolean) => {
    if (!sessionId || leaving) return;
    setLeaving(true);
    setIsRecording(false);
    try {
      if (end) await voiceInterviewApi.endSession(sessionId);
      else await voiceInterviewApi.pauseSession(sessionId);
      endedByUserRef.current = true;
      wsRef.current?.disconnect();
      navigate(end ? '/voice-interview/' + sessionId + '/evaluation' : '/interviews', { replace: true });
    } catch {
      setLeaving(false);
      setError(end ? '结束失败，请重试。' : '暂停失败，请重试。');
    }
  };

  const skipPlayback = () => {
    audioPlayerRef.current?.pause();
    if (drainCheckRef.current) clearInterval(drainCheckRef.current);
    chunkQueueRef.current = [];
    chunkPlaybackSourceRef.current?.stop();
    isChunkPlayingRef.current = false;
    setAiAudio('');
    commitAiMessage(aiTextRef.current);
    setAiSpeaking(false);
    setIsSubmitting(false);
  };

  const handleCloseModal = () => {
    navigate('/interviews');
  };

  // 提交按钮是否可用
  const canSubmit = !leaving && !!userText.trim() && !isAiSpeaking && !isSubmitting && connectionStatus === 'connected';

  if (!autoStartRef.current && !presetVoiceConfig && !resumeSessionId) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center p-6">
        <div className="bg-white dark:bg-slate-800 rounded-2xl border border-slate-100 dark:border-slate-700 shadow-sm p-8 text-center max-w-md w-full">
          <AlertCircle className="w-12 h-12 text-yellow-500 mx-auto mb-4" />
          <p className="text-slate-700 dark:text-slate-200 text-lg font-semibold mb-2">未检测到语音面试配置</p>
          <p className="text-slate-500 dark:text-slate-400 text-sm mb-6">请从面试记录或"语音面试"入口开始</p>
          <button
            onClick={handleCloseModal}
            className="px-6 py-2 bg-primary-500 text-white rounded-lg hover:bg-primary-600 transition-colors"
          >
            返回重新开始
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="pb-10">
      <div className="max-w-7xl mx-auto">
        <InterviewPageHeader
          title="语音模拟面试"
          subtitle="实时语音对话，面试官会根据你的回答持续追问"
          icon={<Mic className="w-6 h-6 text-white" />}
        />

        {error && (
          <div role="status" className="mb-6 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-red-600 dark:text-red-300 px-4 py-3 rounded-xl flex items-center gap-2">
            <AlertCircle className="w-4 h-4" />
            <span className="text-sm">{error}</span>
            <button className="ml-auto text-sm underline" onClick={() => setError(null)}>关闭</button>
          </div>
        )}

        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          <div className="xl:col-span-2 space-y-6">
            <div className="bg-white dark:bg-slate-800 rounded-2xl border border-slate-100 dark:border-slate-700 shadow-sm p-6">
              <div className="flex items-center justify-between mb-6 flex-wrap gap-3">
                <div className="flex items-center gap-3">
                  <button
                    onClick={() => navigate('/interviews')}
                    className="w-9 h-9 rounded-lg bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-600 transition-colors flex items-center justify-center"
                    title="返回面试记录"
                  >
                    <ArrowLeft className="w-4 h-4" />
                  </button>
                  <div>
                    <h2 className="text-lg font-semibold text-slate-900 dark:text-white">{templateName || effectiveSkillId}</h2>
                    <div className="flex items-center gap-2 mt-1">
                      <span className="text-xs px-2 py-0.5 bg-primary-100 dark:bg-primary-900/40 text-primary-600 dark:text-primary-300 rounded-full">
                        {getPhaseLabel(currentPhase)}
                      </span>
                      <span className="text-xs text-slate-500 dark:text-slate-400">
                        {connectionStatus === 'connected' ? '连接正常' : connectionStatus === 'connecting' ? '连接中' : '连接断开'}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-200">
                  <Clock className="w-4 h-4" />
                  <span className="font-mono text-sm tabular-nums">{formatTime(currentTime)}</span>
                </div>
              </div>

              <div className="flex flex-col items-center justify-center py-6">
                <motion.div
                  animate={isAiSpeaking ? { scale: [1, 1.05, 1] } : {}}
                  transition={{ repeat: Infinity, duration: 2 }}
                  className={`w-32 h-32 rounded-full border-4 flex items-center justify-center mb-6 transition-colors
                    ${isAiSpeaking
                      ? 'border-primary-500 bg-primary-50 dark:bg-primary-900/20'
                      : 'border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/60'
                    }`}
                >
                  <Bot className={`w-14 h-14 ${isAiSpeaking ? 'text-primary-500' : 'text-slate-400 dark:text-slate-500'}`} />
                </motion.div>

                <div className="w-full max-w-2xl min-h-[130px] rounded-2xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-700 px-6 py-5 text-center flex items-center justify-center">
                  <AnimatePresence mode="wait">
                    {isAiSpeaking || aiText ? (
                      <motion.p
                        key="ai-active"
                        initial={{ opacity: 0, y: 10 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0 }}
                        className="text-lg md:text-xl font-medium text-slate-800 dark:text-slate-100 leading-relaxed"
                      >
                        {aiText || '思考中...'}
                      </motion.p>
                    ) : (
                      <textarea
                        aria-label="面试回答"
                        className="w-full resize-y bg-transparent text-base leading-7 text-slate-800 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-primary-400 rounded-lg p-2"
                        value={userText}
                        rows={4}
                        maxLength={4000}
                        readOnly={isSubmitting || leaving}
                        onChange={event => {
                          manualDraft.current = true;
                          setIsRecording(false);
                          setUserText(event.target.value);
                        }}
                        onKeyDown={event => {
                          if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && canSubmit) {
                            event.preventDefault();
                            handleSubmitAnswer();
                          }
                        }}
                        placeholder={isRecording ? '正在聆听，转写完成后可修改文字…' : '点击麦克风发言，或在这里输入回答。'}
                      />
                    )}
                  </AnimatePresence>
                </div>
              </div>
            </div>

            <div className="bg-white dark:bg-slate-800 rounded-2xl border border-slate-100 dark:border-slate-700 shadow-sm p-5">
              <div className="flex flex-wrap items-center justify-center gap-3 sm:gap-6">
                <button
                  onClick={() => finish(false)}
                  disabled={leaving || isSubmitting || connectionStatus !== 'connected'}
                  className="px-4 py-2 rounded-xl bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-600 transition-colors disabled:opacity-50"
                  title="暂停"
                >
                  暂停并退出
                </button>

                <AudioRecorder
                  isRecording={isRecording}
                  disabled={leaving || isSubmitting || isAiSpeaking || connectionStatus !== 'connected' || (manualDraft.current && !!userText)}
                  onRecordingChange={recordingChanged}
                  onError={setError}
                  onAudioData={handleAudioData}
                />

                <button
                  onClick={handleSubmitAnswer}
                  disabled={!canSubmit}
                  className={`px-5 py-2.5 rounded-xl font-medium text-sm transition-all ${
                    canSubmit
                      ? 'bg-primary-500 text-white hover:bg-primary-600 shadow-md shadow-primary-500/30'
                      : 'bg-slate-100 dark:bg-slate-700 text-slate-400 dark:text-slate-500 cursor-not-allowed'
                  }`}
                  title="提交回答"
                >
                  <span className="inline-flex items-center gap-1.5">
                    <SendHorizonal className="w-4 h-4" />
                    提交回答
                  </span>
                </button>

                <button
                  onClick={() => finish(true)}
                  disabled={!sessionId || leaving || isSubmitting || endedByUserRef.current}
                  className="px-4 py-2 rounded-xl bg-red-50 dark:bg-red-900/30 text-red-600 dark:text-red-300 hover:bg-red-100 dark:hover:bg-red-900/50 transition-colors disabled:opacity-50"
                  title="结束面试"
                >
                  <span className="inline-flex items-center gap-1">
                    <PhoneOff className="w-4 h-4" />
                    结束
                  </span>
                </button>
              </div>
              <p className="text-center text-xs text-slate-500 dark:text-slate-400 mt-3">
                {isAiSpeaking ? (
                  <button type="button" className="underline text-primary-600" onClick={skipPlayback}>
                    跳过朗读，直接回答
                  </button>
                ) : isSubmitting ? '正在思考...' : isRecording ? '编辑转写文字会停止录音' : '可修改转写文字，按 Ctrl / ⌘ + Enter 提交'}
              </p>
            </div>
          </div>

          <div className="h-[520px] md:h-[560px] xl:h-[calc(100vh-240px)] xl:max-h-[760px] bg-white dark:bg-slate-800 rounded-2xl border border-slate-100 dark:border-slate-700 shadow-sm overflow-hidden">
            <RealtimeSubtitle
              messages={messages}
              userText={userText}
              aiText={aiText}
              isAiSpeaking={isAiSpeaking}
            />
          </div>
        </div>
      </div>

      {aiAudio && (
        <audio
          ref={audioPlayerRef}
          src={`data:audio/wav;base64,${aiAudio}`}
          onEnded={() => {
            setAiSpeaking(false);
            setIsSubmitting(false);
            commitAiMessage(aiText.trim());
            setAiText('');
            setAiAudio('');
          }}
          onError={() => {
            setError('音频播放失败，请查看文字问题。');
            skipPlayback();
          }}
          onPlay={() => setAiSpeaking(true)}
          autoPlay
          style={{ display: 'none' }}
        />
      )}
    </div>
  );
}
