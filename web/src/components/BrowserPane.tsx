import React, { useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  List,
  Space,
  Splitter,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import {
  ArrowRightOutlined,
  ClearOutlined,
  CopyOutlined,
  ExpandOutlined,
  GlobalOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import { formatTime } from '../api';
import type { LogEntry, RunRecord, RunnerState, StepItem } from '../types';

const { Text } = Typography;

interface BrowserPaneProps {
  runner: RunnerState;
  vncUrl: string | null;
  vncLoaded: boolean;
  vncFrameKey: number;
  historyRuns: RunRecord[];
  activeBottomTab: string;
  onBottomTabChange: (tab: string) => void;
  onStartBrowser: () => Promise<void>;
  onRestartBrowser: () => Promise<void>;
  onReloadVnc: () => void;
  onNavigate: (url: string) => Promise<void>;
  onResume: () => void;
  onClearLogs: () => void;
  onCopyResults: () => void;
  onSelectHistoryRun: (run: RunRecord) => void;
}

export const BrowserPane: React.FC<BrowserPaneProps> = ({
  runner,
  vncUrl,
  vncLoaded,
  vncFrameKey,
  historyRuns,
  activeBottomTab,
  onBottomTabChange,
  onStartBrowser,
  onRestartBrowser,
  onReloadVnc,
  onNavigate,
  onResume,
  onClearLogs,
  onCopyResults,
  onSelectHistoryRun,
}) => {
  const [urlInput, setUrlInput] = useState('');
  const [startingBrowser, setStartingBrowser] = useState(false);
  const [restartingBrowser, setRestartingBrowser] = useState(false);
  const logsEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (runner.current_url) {
      setUrlInput(runner.current_url);
    }
  }, [runner.current_url]);

  useEffect(() => {
    if (activeBottomTab === 'logs') {
      logsEndRef.current?.scrollIntoView({ behavior: 'auto' });
    }
  }, [runner.logs.length, activeBottomTab]);

  const isPaused = runner.status === 'paused' || runner.status === 'waiting_human';
  const resultSteps: StepItem[] = (runner.steps || []).filter((s) => s.result || s.error);

  const handleStart = async () => {
    setStartingBrowser(true);
    try {
      await onStartBrowser();
    } finally {
      setStartingBrowser(false);
    }
  };

  const handleRestart = async () => {
    setRestartingBrowser(true);
    try {
      await onRestartBrowser();
    } finally {
      setRestartingBrowser(false);
    }
  };

  const handleGo = () => {
    if (!urlInput.trim()) return;
    onNavigate(urlInput.trim());
  };

  return (
    <div className="pane-right-col">
      <Splitter layout="vertical" style={{ height: '100%' }}>
        {/* Upper: Live Browser */}
        <Splitter.Panel defaultSize="68%" min="35%">
          <div style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
            <div
              style={{
                padding: '6px 10px',
                background: '#11141b',
                borderBottom: '1px solid #262c3a',
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                flexShrink: 0,
              }}
            >
              <Space.Compact style={{ flex: 1 }}>
                <Input
                  size="small"
                  prefix={<GlobalOutlined style={{ color: '#6b7280' }} />}
                  value={urlInput}
                  onChange={(e) => setUrlInput(e.target.value)}
                  onPressEnter={handleGo}
                  placeholder="输入网址后回车，直接控制右侧浏览器跳转..."
                  style={{ fontFamily: 'var(--mono)', fontSize: 12 }}
                />
                <Button size="small" icon={<ArrowRightOutlined />} onClick={handleGo}>
                  跳转
                </Button>
              </Space.Compact>

              <Space size={6}>
                <Tooltip title="重启 Chromium 并清空 Cookie">
                  <Button
                    size="small"
                    icon={<SyncOutlined spin={restartingBrowser} />}
                    loading={restartingBrowser}
                    onClick={handleRestart}
                  >
                    重启浏览器
                  </Button>
                </Tooltip>
                <Tooltip title="重新连接 noVNC 实时画面">
                  <Button size="small" icon={<ReloadOutlined />} onClick={onReloadVnc}>
                    刷新画面
                  </Button>
                </Tooltip>
                <Tooltip title="新标签页全屏打开 noVNC">
                  <Button
                    size="small"
                    type="text"
                    icon={<ExpandOutlined />}
                    disabled={!vncUrl}
                    onClick={() => vncUrl && window.open(vncUrl, '_blank', 'noopener,noreferrer')}
                  >
                    全屏
                  </Button>
                </Tooltip>
              </Space>
            </div>

            {isPaused && (
              <Alert
                type="warning"
                banner
                showIcon
                message={runner.waiting_message || '已暂停，请直接在下方浏览器中操作完成后点击继续'}
                action={
                  <Button size="small" type="primary" icon={<PlayCircleOutlined />} onClick={onResume}>
                    我已操作完成，继续执行
                  </Button>
                }
              />
            )}

            <div className="vnc-frame-wrap">
              <iframe key={vncFrameKey} src={vncLoaded && vncUrl ? vncUrl : 'about:blank'} title="Live Browser" />
              {!runner.browser_ready && !vncLoaded && (
                <div className="vnc-overlay">
                  <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description={
                      <Space direction="vertical" size={4}>
                        <Text strong style={{ fontSize: 14 }}>
                          实时浏览器会话尚未启动
                        </Text>
                        <Text type="secondary" style={{ fontSize: 12.5 }}>
                          点击「运行全部」会自动启动 Chromium，也可以先点下方按钮打开空白浏览器提前手动登录。
                        </Text>
                      </Space>
                    }
                  >
                    <Button
                      type="primary"
                      icon={<GlobalOutlined />}
                      loading={startingBrowser}
                      onClick={handleStart}
                    >
                      启动实时浏览器
                    </Button>
                  </Empty>
                </div>
              )}
            </div>
          </div>
        </Splitter.Panel>

        {/* Lower: Logs / Results / History */}
        <Splitter.Panel defaultSize="32%" min="18%">
          <div style={{ display: 'flex', flexDirection: 'column', height: '100%', background: '#11141b' }}>
            <Tabs
              size="small"
              activeKey={activeBottomTab}
              onChange={onBottomTabChange}
              tabBarStyle={{ padding: '0 12px', borderBottom: '1px solid #262c3a' }}
              tabBarExtraContent={
                <Space size={4}>
                  <Button size="small" type="text" icon={<CopyOutlined />} onClick={onCopyResults}>
                    复制结果
                  </Button>
                  <Button size="small" type="text" icon={<ClearOutlined />} onClick={onClearLogs}>
                    清空日志
                  </Button>
                </Space>
              }
              items={[
                { key: 'logs', label: `实时日志 (${runner.logs.length})` },
                { key: 'results', label: `步骤结果汇总 (${resultSteps.length})` },
                { key: 'history', label: '运行历史' },
              ]}
            />

            <div style={{ flex: 1, overflowY: 'auto', padding: '8px 12px' }}>
              {activeBottomTab === 'logs' && (
                runner.logs.length ? (
                  <div>
                    {runner.logs.map((l: LogEntry, i: number) => (
                      <div key={`${l.ts}-${i}`} className="log-line">
                        <span className="log-ts">{formatTime(l.ts)}</span>
                        <span className={`log-${l.level || 'info'}`}>{l.message}</span>
                      </div>
                    ))}
                    <div ref={logsEndRef} />
                  </div>
                ) : (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无日志，点击顶部「运行全部」开始执行脚本" />
                )
              )}

              {activeBottomTab === 'results' && (
                resultSteps.length ? (
                  <Space direction="vertical" size={8} style={{ width: '100%' }}>
                    {resultSteps.map((s) => (
                      <Card
                        key={s.index}
                        size="small"
                        title={`第 ${s.index + 1} 步 · ${s.title}`}
                        extra={s.duration != null ? <Text type="secondary">{s.duration}s</Text> : null}
                      >
                        <pre className="code-pre">
                          {s.error ? `失败：${s.error}` : s.result}
                        </pre>
                      </Card>
                    ))}
                  </Space>
                ) : (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="执行完成后，每一步的提取结果会汇总显示在这里" />
                )
              )}

              {activeBottomTab === 'history' && (
                historyRuns.length ? (
                  <List
                    size="small"
                    dataSource={historyRuns}
                    renderItem={(item) => (
                      <List.Item
                        style={{
                          cursor: 'pointer',
                          padding: '8px 10px',
                          borderRadius: 6,
                          marginBottom: 6,
                          background: '#171b24',
                          border: '1px solid #262c3a',
                        }}
                        onClick={() => onSelectHistoryRun(item)}
                      >
                        <Space>
                          <Text strong>{item.script_name || '未命名脚本'}</Text>
                          <Text type="secondary" style={{ fontSize: 12 }}>
                            {formatTime(item.started_at)} · {item.duration || 0}s
                          </Text>
                        </Space>
                        <Tag
                          color={
                            item.status === 'success'
                              ? 'success'
                              : item.status === 'failed'
                                ? 'error'
                                : 'default'
                          }
                          style={{ margin: 0 }}
                        >
                          {item.status}
                        </Tag>
                      </List.Item>
                    )}
                  />
                ) : (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无历史运行记录" />
                )
              )}
            </div>
          </div>
        </Splitter.Panel>
      </Splitter>
    </div>
  );
};
