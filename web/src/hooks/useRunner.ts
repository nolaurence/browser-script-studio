import { App } from 'antd';
import { useEffect, useRef, useState } from 'react';
import { post } from '../api';
import type { LogEntry, RunnerState } from '../types';

const initialState: RunnerState = {
  status: 'idle',
  run_id: null,
  script_name: '',
  current_step: null,
  browser_ready: false,
  current_url: '',
  waiting_message: '',
  verification_required: false,
  steps: [],
  logs: [],
};

type RunnerEvent = { type: 'state'; data: RunnerState } | { type: 'log'; data: LogEntry };

export function useRunner() {
  const { message } = App.useApp();
  const [runner, setRunner] = useState(initialState);
  const [connected, setConnected] = useState(false);
  const [starting, setStarting] = useState(false);
  const clearedThrough = useRef(0);

  useEffect(() => {
    let disposed = false;
    let socket: WebSocket;
    let reconnectTimer: number;
    const connect = () => {
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      socket = new WebSocket(`${protocol}//${window.location.host}/ws`);
      socket.onmessage = (event) => {
        if (disposed) return;
        let msg: RunnerEvent;
        try {
          msg = JSON.parse(event.data);
        } catch {
          return;
        }
        if (msg.type === 'state') {
          setConnected(true);
          const state = msg.data;
          setRunner({ ...state, logs: state.logs.filter((log) => log.ts > clearedThrough.current) });
        } else if (msg.type === 'log') {
          setRunner((prev) => ({ ...prev, logs: [...prev.logs, msg.data].slice(-500) }));
        }
      };
      socket.onclose = () => {
        if (disposed) return;
        setConnected(false);
        reconnectTimer = window.setTimeout(connect, 2000);
      };
    };

    connect();
    const heartbeat = window.setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) socket.send('ping');
    }, 25000);
    return () => {
      disposed = true;
      window.clearTimeout(reconnectTimer);
      window.clearInterval(heartbeat);
      socket.close();
    };
  }, []);

  function clearLogs() {
    clearedThrough.current = runner.logs.at(-1)?.ts ?? clearedThrough.current;
    setRunner((prev) => ({ ...prev, logs: [] }));
  }

  async function start(payload: {
    yaml: string;
    variables: Record<string, string>;
    script_name: string;
    start_step: number;
    end_step: number | null;
    reset_browser: boolean;
  }) {
    setStarting(true);
    try {
      return await post<{ run_id: string }>('/api/run', payload);
    } finally {
      setStarting(false);
    }
  }

  async function control(action: 'pause' | 'resume' | 'stop') {
    try {
      await post(`/api/${action}`);
    } catch (error) {
      message.error((error as Error).message);
    }
  }

  return { runner, connected, starting, start, control, clearLogs };
}
