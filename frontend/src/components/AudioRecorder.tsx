import { useEffect, useRef, useState } from 'react';
import { Mic, MicOff } from 'lucide-react';

interface AudioRecorderProps {
  isRecording: boolean;
  disabled: boolean;
  onRecordingChange: (recording: boolean) => void;
  onAudioData: (audio: string) => void;
  onError: (message: string) => void;
}

export default function AudioRecorder({
  isRecording, disabled, onRecordingChange, onAudioData, onError,
}: AudioRecorderProps) {
  const [volume, setVolume] = useState(0);
  const send = useRef(onAudioData);
  send.current = onAudioData;

  useEffect(() => {
    if (!isRecording || disabled) return;
    let closed = false;
    let stream: MediaStream | undefined;
    let context: AudioContext | undefined;
    let processor: AudioWorkletNode | undefined;

    const release = () => {
      closed = true;
      processor?.port.close();
      processor?.disconnect();
      stream?.getTracks().forEach(track => track.stop());
      if (context && context.state !== 'closed') void context.close();
    };

    const start = async () => {
      try {
        if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
          throw new Error('secure-context');
        }
        context = new AudioContext({ sampleRate: 16000 });
        await context.resume();
        if (closed) return;
        await context.audioWorklet.addModule('/voice-pcm.js');
        if (closed) return;
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
        });
        if (closed) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        processor = new AudioWorkletNode(context, 'voice-pcm', { numberOfOutputs: 0 });
        processor.port.onmessage = ({ data }: MessageEvent<Int16Array>) => {
          if (closed) return;
          const peak = data.reduce((max, n) => Math.max(max, Math.abs(n)), 0);
          setVolume(Math.min(255, peak / 64));
          send.current(btoa(String.fromCharCode(...new Uint8Array(data.buffer))));
        };
        context.createMediaStreamSource(stream).connect(processor);
        const lost = () => {
          if (closed) return;
          onRecordingChange(false);
          onError('麦克风已断开，可以重新开启或直接输入回答。');
        };
        stream.getAudioTracks().forEach(track => { track.onended = lost; });
        processor.onprocessorerror = lost;
      } catch (error) {
        if (closed) return;
        release();
        onRecordingChange(false);
        onError(error instanceof Error && error.message === 'secure-context'
          ? '请通过 HTTPS 或 localhost 使用麦克风，也可以直接输入回答。'
          : '麦克风不可用，请检查浏览器权限或直接输入回答。');
      }
    };
    void start();
    return release;
  }, [isRecording, disabled, onRecordingChange, onError]);

  const toggleRecording = () => {
    setVolume(0);
    onRecordingChange(!isRecording);
  };

  return (
    <div className="relative flex items-center justify-center">
      {/* Volume Ripple Effect when recording */}
      {isRecording && (
        <div
          className="absolute rounded-full border border-primary-500/50 pointer-events-none transition-all duration-75"
          style={{
            width: `${100 + (volume / 255) * 100}%`,
            height: `${100 + (volume / 255) * 100}%`,
            opacity: Math.max(0, 1 - (volume / 255) * 1.5),
          }}
        />
      )}

      {/* Record button */}
      <button
        onClick={toggleRecording}
        disabled={disabled}
        aria-pressed={isRecording}
        aria-label={isRecording ? '停止录音' : '开始说话'}
        className={`
          relative z-10 disabled:opacity-40 w-16 h-16 rounded-full flex items-center justify-center
          transition-all duration-300 shadow-xl
          ${isRecording
            ? 'bg-primary-500 hover:bg-primary-600 shadow-primary-500/40'
            : 'bg-slate-700 hover:bg-slate-600 shadow-slate-900/50'
          }
        `}
        title={isRecording ? '停止录音' : '开始说话'}
      >
        {isRecording ? (
          <Mic className="w-7 h-7 text-white" />
        ) : (
          <MicOff className="w-7 h-7 text-slate-300" />
        )}
      </button>
    </div>
  );
}
