import { useContext } from 'react';
import { Badge, Button, Tooltip } from 'antd';
import {
  CodeOutlined,
  MoonOutlined,
  PauseCircleOutlined,
  PlayCircleOutlined,
  SettingOutlined,
  StopOutlined,
  SunOutlined,
} from '@ant-design/icons';
import { ColorModeContext } from '../theme';
import type { RunnerState } from '../types';

interface StudioHeaderProps {
  runner: RunnerState;
  connected: boolean;
  canRun: boolean;
  starting: boolean;
  hasApiKey: boolean;
  onRun: () => void;
  onControl: (action: 'pause' | 'resume' | 'stop') => void;
  onConfigure: () => void;
}

function runnerStatus(runner: RunnerState, connected: boolean) {
  if (!connected) return { color: 'warning', text: '连接中' } as const;
  switch (runner.status) {
    case 'running':
      return { color: 'processing', text: `运行中 · 第 ${(runner.current_step ?? 0) + 1} 步` } as const;
    case 'paused':
      return { color: 'warning', text: '已暂停' } as const;
    case 'waiting_human':
      return { color: 'warning', text: runner.verification_required ? '等待验证' : '等待人工接管' } as const;
    case 'stopping':
      return { color: 'error', text: '正在停止' } as const;
    default:
      return runner.browser_ready
        ? ({ color: 'success', text: '浏览器就绪' } as const)
        : ({ color: 'default', text: '空闲' } as const);
  }
}

export function StudioHeader({
  runner,
  connected,
  canRun,
  starting,
  hasApiKey,
  onRun,
  onControl,
  onConfigure,
}: StudioHeaderProps) {
  const { mode, toggleMode } = useContext(ColorModeContext);
  const themeLabel = mode === 'dark' ? '切换到浅色模式' : '切换到深色模式';
  const status = runnerStatus(runner, connected);
  const paused = runner.status === 'paused' || runner.status === 'waiting_human';

  return (
    <header className="studio-header">
      <div className="brand">
        <span className="brand-logo">
          <CodeOutlined />
        </span>
        <span className="brand-name">Browser Script Studio</span>
        <Badge className="runner-status" status={status.color} text={status.text} />
      </div>
      <div className="run-controls">
        <Button
          type="primary"
          icon={<PlayCircleOutlined />}
          disabled={!canRun}
          loading={starting}
          onClick={onRun}
        >
          运行全部
        </Button>
        {paused ? (
          <Button
            type="primary"
            disabled={!connected}
            icon={<PlayCircleOutlined />}
            onClick={() => onControl('resume')}
          >
            继续执行
          </Button>
        ) : (
          <Button
            disabled={!connected || runner.status !== 'running'}
            icon={<PauseCircleOutlined />}
            onClick={() => onControl('pause')}
          >
            暂停
          </Button>
        )}
        <Button
          danger
          icon={<StopOutlined />}
          disabled={!connected || runner.status === 'idle' || runner.status === 'stopping'}
          onClick={() => onControl('stop')}
        >
          停止
        </Button>
      </div>
      <div className="studio-settings">
        <Tooltip title={themeLabel}>
          <Button
            type="text"
            icon={mode === 'dark' ? <SunOutlined /> : <MoonOutlined />}
            aria-label={themeLabel}
            onClick={toggleMode}
          />
        </Tooltip>
        <Badge dot={!hasApiKey} offset={[-2, 2]}>
          <Button icon={<SettingOutlined />} onClick={onConfigure}>
            模型配置
          </Button>
        </Badge>
      </div>
    </header>
  );
}
