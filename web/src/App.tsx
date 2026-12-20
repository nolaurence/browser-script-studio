import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  App as AntdApp,
  Badge,
  Button,
  Input,
  Layout,
  Popconfirm,
  Segmented,
  Select,
  Space,
  Splitter,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import {
  DeleteOutlined,
  PauseCircleOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  QuestionCircleOutlined,
  SaveOutlined,
  SettingOutlined,
  StopOutlined,
} from '@ant-design/icons';
import { api } from './api';
import { BrowserPane } from './components/BrowserPane';
import { ConfigModal } from './components/ConfigModal';
import { HelpModal } from './components/HelpModal';
import { StepList } from './components/StepList';
import { YamlEditor } from './components/YamlEditor';
import type {
  ConfigResponse,
  LlmConfig,
  ParsedScript,
  RunRecord,
  RunnerState,
  ScriptItem,
  StepItem,
} from './types';

const { Header, Content } = Layout;
const { Text } = Typography;

type LeftViewMode = 'split' | 'yaml' | 'steps';

const INITIAL_RUNNER: RunnerState = {
  status: 'idle',
  run_id: null,
  script_name: '',
  current_step: null,
  browser_ready: false,
  current_url: '',
  waiting_message: '',
  steps: [],
  logs: [],
};

export default function App() {
  const { message } = AntdApp.useApp();

  const [scripts, setScripts] = useState<ScriptItem[]>([]);
  const [currentScriptId, setCurrentScriptId] = useState<string | null>(null);
  const [scriptName, setScriptName] = useState('');
  const [yamlText, setYamlText] = useState('');
  const [varOverrides, setVarOverrides] = useState<Record<string, string>>({});
  const [parsed, setParsed] = useState<ParsedScript | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<LeftViewMode>('split');
  const [resetBrowserBeforeRun, setResetBrowserBeforeRun] = useState(false);

  const [runner, setRunner] = useState<RunnerState>(INITIAL_RUNNER);
  const [historyRuns, setHistoryRuns] = useState<RunRecord[]>([]);
  const [activeBottomTab, setActiveBottomTab] = useState('logs');

  const [config, setConfig] = useState<LlmConfig | null>(null);
  const [hasApiKey, setHasApiKey] = useState(false);
  const [defaults, setDefaults] = useState<{ endpoints: Record<string, string>; models: Record<string, string> }>({
    endpoints: {},
    models: {},
  });
  const [vncPassword, setVncPassword] = useState('youvncpassword');
  const [vncLoaded, setVncLoaded] = useState(false);
  const [vncFrameKey, setVncFrameKey] = useState(1);

  const [configModalOpen, setConfigModalOpen] = useState(false);
  const [savingConfig, setSavingConfig] = useState(false);
  const [helpModalOpen, setHelpModalOpen] = useState(false);

  const parseTimerRef = useRef<number | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const vncUrl = useMemo(() => {
    const pwd = encodeURIComponent(vncPassword || 'youvncpassword');
    return `/vnc/vnc.html?autoconnect=true&resize=scale&reconnect=true&path=vnc/websockify&password=${pwd}`;
  }, [vncPassword]);

  const loadConfig = useCallback(async () => {
    const data = await api<ConfigResponse>('/api/config');
    setConfig(data.config);
    setHasApiKey(data.has_api_key);
    setDefaults(data.defaults || { endpoints: {}, models: {} });
    setVncPassword(data.vnc_password || 'youvncpassword');
  }, []);

  const parseYaml = useCallback(async (text: string, vars: Record<string, string>, name: string) => {
    try {
      const resp = await api<{ ok: boolean; parsed?: ParsedScript; error?: string }>('/api/parse', {
        method: 'POST',
        body: JSON.stringify({ yaml: text, variables: vars, name }),
      });
      if (!resp.ok || !resp.parsed) {
        setParsed(null);
        setParseError(resp.error || 'YAML 解析失败');
        return;
      }
      setParsed(resp.parsed);
      setParseError(null);
    } catch (e) {
      setParsed(null);
      setParseError((e as Error).message);
    }
  }, []);

  const selectScriptByItem = useCallback(
    (item: ScriptItem) => {
      setCurrentScriptId(item.id);
      setScriptName(item.name);
      setYamlText(item.yaml);
      setVarOverrides({});
      parseYaml(item.yaml, {}, item.name);
    },
    [parseYaml],
  );

  const loadScripts = useCallback(
    async (preferId?: string | null) => {
      const data = await api<{ scripts: ScriptItem[] }>('/api/scripts');
      const list = data.scripts || [];
      setScripts(list);
      const target = preferId ? list.find((s) => s.id === preferId) : list[0];
      if (target) {
        selectScriptByItem(target);
      }
    },
    [selectScriptByItem],
  );

  const loadHistory = useCallback(async () => {
    try {
      const data = await api<{ runs: RunRecord[] }>('/api/runs');
      setHistoryRuns(data.runs || []);
    } catch (e) {
      message.error(`加载历史失败：${(e as Error).message}`);
    }
  }, [message]);

  // Initial load + WebSocket subscription
  useEffect(() => {
    loadConfig().catch((e) => message.error((e as Error).message));
    loadScripts().catch((e) => message.error((e as Error).message));

    let closed = false;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;

    const connect = () => {
      if (closed) return;
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(`${proto}//${window.location.host}/ws`);
      wsRef.current = ws;

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'state') {
            setRunner(msg.data);
            if (msg.data?.browser_ready) {
              setVncLoaded(true);
            }
          } else if (msg.type === 'log') {
            setRunner((prev) => ({
              ...prev,
              logs: [...(prev.logs || []), msg.data].slice(-500),
            }));
          }
        } catch {
          // ignore malformed event
        }
      };

      ws.onclose = () => {
        if (!closed) {
          reconnectTimer = window.setTimeout(connect, 2000);
        }
      };
    };

    connect();
    pingTimer = window.setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send('ping');
      }
    }, 25000);

    return () => {
      closed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      wsRef.current?.close();
    };
  }, [loadConfig, loadScripts, message]);

  // Debounced YAML parse on edit
  const scheduleParse = useCallback(
    (nextYaml: string, nextVars: Record<string, string>, nextName: string) => {
      if (parseTimerRef.current) window.clearTimeout(parseTimerRef.current);
      parseTimerRef.current = window.setTimeout(() => {
        parseYaml(nextYaml, nextVars, nextName);
      }, 240);
    },
    [parseYaml],
  );

  const handleYamlChange = (next: string) => {
    setYamlText(next);
    scheduleParse(next, varOverrides, scriptName);
  };

  const handleVarChange = (key: string, val: string) => {
    const nextVars = { ...varOverrides, [key]: val };
    setVarOverrides(nextVars);
    scheduleParse(yamlText, nextVars, scriptName);
  };

  const handleSaveScript = async () => {
    try {
      const resp = await api<{ script: ScriptItem }>('/api/scripts', {
        method: 'POST',
        body: JSON.stringify({
          id: currentScriptId,
          name: scriptName.trim() || '未命名脚本',
          yaml: yamlText,
        }),
      });
      await loadScripts(resp.script.id);
      message.success('脚本已保存');
    } catch (e) {
      message.error(`保存失败：${(e as Error).message}`);
    }
  };

  const handleNewScript = () => {
    const template = `name: 新建多步脚本\nvariables:\n  keyword: AI\nsteps:\n  - goto: https://example.com\n  - 提取页面标题和正文内容\n`;
    setCurrentScriptId(null);
    setScriptName('新建多步脚本');
    setYamlText(template);
    setVarOverrides({});
    parseYaml(template, {}, '新建多步脚本');
    message.info('已创建新脚本，编辑后记得点击「保存」');
  };

  const handleDeleteScript = async () => {
    if (!currentScriptId) return;
    try {
      await api(`/api/scripts/${encodeURIComponent(currentScriptId)}`, { method: 'DELETE' });
      message.success('脚本已删除');
      await loadScripts();
    } catch (e) {
      message.error((e as Error).message);
    }
  };

  const handleExportYaml = () => {
    const blob = new Blob([yamlText], { type: 'text/yaml;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${scriptName.trim() || 'script'}.yaml`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const handleRun = async (startStep = 0, endStep: number | null = null, resetBrowser = false) => {
    try {
      await api('/api/run', {
        method: 'POST',
        body: JSON.stringify({
          yaml: yamlText,
          variables: varOverrides,
          start_step: startStep,
          end_step: endStep,
          script_name: scriptName.trim(),
          reset_browser: resetBrowser,
        }),
      });
      setVncLoaded(true);
      setActiveBottomTab('logs');
    } catch (e) {
      const msg = (e as Error).message;
      message.error(msg);
      if (msg.includes('API Key')) {
        setConfigModalOpen(true);
      }
    }
  };

  const handleSaveConfig = async (values: LlmConfig) => {
    setSavingConfig(true);
    try {
      const resp = await api<{ config: LlmConfig; has_api_key: boolean }>('/api/config', {
        method: 'PUT',
        body: JSON.stringify(values),
      });
      setConfig(resp.config);
      setHasApiKey(resp.has_api_key);
      setConfigModalOpen(false);
      message.success('模型配置已保存');
    } catch (e) {
      message.error(`保存配置失败：${(e as Error).message}`);
    } finally {
      setSavingConfig(false);
    }
  };

  const handleCopyResults = async () => {
    const list = (runner.steps || []).filter((s) => s.result || s.error);
    if (!list.length) {
      message.warning('当前暂无可复制的结果');
      return;
    }
    const text = list
      .map((s) => `### 第 ${s.index + 1} 步：${s.title}\n${s.error ? `错误：${s.error}` : s.result}`)
      .join('\n\n');
    await navigator.clipboard.writeText(text).catch(() => {});
    message.success('已复制全部步骤结果');
  };

  // Merge parsed steps with live execution states
  const mergedSteps: StepItem[] = useMemo(() => {
    const parsedSteps = parsed?.steps || [];
    const runnerSteps = runner.steps || [];
    if (!parsedSteps.length) return runnerSteps;
    return parsedSteps.map((ps, i) => {
      const rs = runnerSteps[i];
      if (rs && rs.kind === ps.kind && rs.title === ps.title) {
        return { ...ps, ...rs };
      }
      return { ...ps, status: ps.disabled ? 'skipped' : 'pending' };
    });
  }, [parsed, runner.steps]);

  const varKeys = useMemo(() => Object.keys(parsed?.variables || {}), [parsed]);

  const isIdle = runner.status === 'idle';
  const isRunning = runner.status === 'running';
  const isPaused = runner.status === 'paused' || runner.status === 'waiting_human';

  const statusTag = useMemo(() => {
    if (isIdle) {
      return (
        <Tag color={runner.browser_ready ? 'success' : 'default'} style={{ margin: 0 }}>
          {runner.browser_ready ? '● 浏览器就绪' : '● 空闲'}
        </Tag>
      );
    }
    if (isRunning) {
      const cur = runner.current_step != null ? `第 ${runner.current_step + 1} 步` : '';
      return (
        <Tag color="processing" style={{ margin: 0 }}>
          ● 运行中 {cur}
        </Tag>
      );
    }
    if (isPaused) {
      return (
        <Tag color="warning" style={{ margin: 0 }}>
          ● {runner.status === 'waiting_human' ? '等待人工接管' : '已暂停'}
        </Tag>
      );
    }
    return (
      <Tag color="error" style={{ margin: 0 }}>
        ● 正在停止
      </Tag>
    );
  }, [isIdle, isRunning, isPaused, runner.browser_ready, runner.current_step, runner.status]);

  return (
    <Layout className="studio-layout">
      {/* Top Navigation */}
      <Header className="studio-header">
        <Space size={8} style={{ minWidth: 0 }}>
          <Space size={8} style={{ marginRight: 4 }}>
            <span className="brand-logo">BS</span>
            <Text strong style={{ fontSize: 14, whiteSpace: 'nowrap' }}>
              Browser Script Studio
            </Text>
          </Space>

          <Select
            size="small"
            style={{ width: 220 }}
            value={currentScriptId || undefined}
            placeholder="选择已保存脚本"
            options={scripts.map((s) => ({ value: s.id, label: s.name }))}
            onChange={(id) => {
              const found = scripts.find((s) => s.id === id);
              if (found) selectScriptByItem(found);
            }}
          />
          <Button size="small" icon={<PlusOutlined />} onClick={handleNewScript}>
            新建
          </Button>
          <Button size="small" icon={<SaveOutlined />} onClick={handleSaveScript}>
            保存
          </Button>
          <Popconfirm
            title="确定删除当前脚本吗？"
            okText="删除"
            cancelText="取消"
            disabled={!currentScriptId}
            onConfirm={handleDeleteScript}
          >
            <Button size="small" type="text" danger icon={<DeleteOutlined />} disabled={!currentScriptId}>
              删除
            </Button>
          </Popconfirm>
        </Space>

        <Space size={8}>
          <Button
            type="primary"
            icon={<PlayCircleOutlined />}
            disabled={!isIdle}
            onClick={() => handleRun(0, null, resetBrowserBeforeRun)}
          >
            运行全部
          </Button>
          {isPaused ? (
            <Button
              type="primary"
              style={{ background: '#f59e0b', borderColor: '#f59e0b', color: '#111', fontWeight: 600 }}
              icon={<PlayCircleOutlined />}
              onClick={() => api('/api/resume', { method: 'POST' }).catch((e) => message.error((e as Error).message))}
            >
              继续执行
            </Button>
          ) : (
            <Button
              icon={<PauseCircleOutlined />}
              disabled={!isRunning}
              onClick={() => api('/api/pause', { method: 'POST' }).catch((e) => message.error((e as Error).message))}
            >
              暂停
            </Button>
          )}
          <Button
            danger
            icon={<StopOutlined />}
            disabled={isIdle || runner.status === 'stopping'}
            onClick={() => api('/api/stop', { method: 'POST' }).catch((e) => message.error((e as Error).message))}
          >
            停止
          </Button>
        </Space>

        <Space size={10}>
          {statusTag}
          <Badge dot={!hasApiKey} offset={[-2, 2]}>
            <Button icon={<SettingOutlined />} onClick={() => setConfigModalOpen(true)}>
              模型配置
            </Button>
          </Badge>
        </Space>
      </Header>

      {/* Main Split Workspace */}
      <Content style={{ height: 'calc(100vh - 54px)', overflow: 'hidden' }}>
        <Splitter style={{ height: '100%' }}>
          {/* Left Pane: YAML + Steps */}
          <Splitter.Panel defaultSize="46%" min="28%" max="70%">
            <div className="pane-col">
              <div
                style={{
                  padding: '8px 12px',
                  borderBottom: '1px solid #262c3a',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  flexShrink: 0,
                }}
              >
                <Input
                  size="small"
                  value={scriptName}
                  onChange={(e) => setScriptName(e.target.value)}
                  placeholder="输入脚本名称..."
                  style={{ flex: 1 }}
                />
                <Segmented
                  size="small"
                  value={viewMode}
                  onChange={(v) => setViewMode(v as LeftViewMode)}
                  options={[
                    { label: '分屏', value: 'split' },
                    { label: '仅 YAML', value: 'yaml' },
                    { label: '仅步骤', value: 'steps' },
                  ]}
                />
                <Tooltip title="查看 YAML 多步脚本语法示例">
                  <Button size="small" icon={<QuestionCircleOutlined />} onClick={() => setHelpModalOpen(true)}>
                    语法
                  </Button>
                </Tooltip>
              </div>

              {varKeys.length > 0 && (
                <div
                  style={{
                    padding: '7px 12px',
                    borderBottom: '1px solid #262c3a',
                    background: 'rgba(79, 140, 255, 0.06)',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    flexWrap: 'wrap',
                    flexShrink: 0,
                  }}
                >
                  <Text type="secondary" strong style={{ fontSize: 12 }}>
                    入参变量：
                  </Text>
                  {varKeys.map((k) => (
                    <Input
                      key={k}
                      size="small"
                      addonBefore={<span style={{ fontFamily: 'var(--mono)', fontSize: 11 }}>{`{{${k}}}`}</span>}
                      value={k in varOverrides ? varOverrides[k] : (parsed?.variables?.[k] ?? '')}
                      onChange={(e) => handleVarChange(k, e.target.value)}
                      style={{ width: 200 }}
                    />
                  ))}
                </div>
              )}

              <div style={{ flex: 1, overflow: 'hidden' }}>
                {viewMode === 'split' && (
                  <Splitter layout="vertical" style={{ height: '100%' }}>
                    <Splitter.Panel defaultSize="46%" min="22%">
                      <YamlEditor
                        value={yamlText}
                        onChange={handleYamlChange}
                        onSave={handleSaveScript}
                        onExport={handleExportYaml}
                        parseError={parseError}
                        stepsCount={parsed?.steps?.length || 0}
                      />
                    </Splitter.Panel>
                    <Splitter.Panel defaultSize="54%" min="22%">
                      <StepList
                        steps={mergedSteps}
                        isBusy={!isIdle}
                        resetBrowser={resetBrowserBeforeRun}
                        onResetBrowserChange={setResetBrowserBeforeRun}
                        onRunOne={(idx) => handleRun(idx, idx, false)}
                        onRunFrom={(idx) => handleRun(idx, null, false)}
                      />
                    </Splitter.Panel>
                  </Splitter>
                )}

                {viewMode === 'yaml' && (
                  <YamlEditor
                    value={yamlText}
                    onChange={handleYamlChange}
                    onSave={handleSaveScript}
                    onExport={handleExportYaml}
                    parseError={parseError}
                    stepsCount={parsed?.steps?.length || 0}
                  />
                )}

                {viewMode === 'steps' && (
                  <StepList
                    steps={mergedSteps}
                    isBusy={!isIdle}
                    resetBrowser={resetBrowserBeforeRun}
                    onResetBrowserChange={setResetBrowserBeforeRun}
                    onRunOne={(idx) => handleRun(idx, idx, false)}
                    onRunFrom={(idx) => handleRun(idx, null, false)}
                  />
                )}
              </div>
            </div>
          </Splitter.Panel>

          {/* Right Pane: Live Browser + Bottom Output */}
          <Splitter.Panel defaultSize="54%" min="30%">
            <BrowserPane
              runner={runner}
              vncPassword={vncPassword}
              vncUrl={vncUrl}
              vncLoaded={vncLoaded}
              vncFrameKey={vncFrameKey}
              historyRuns={historyRuns}
              activeBottomTab={activeBottomTab}
              onBottomTabChange={(tab) => {
                setActiveBottomTab(tab);
                if (tab === 'history') loadHistory();
              }}
              onStartBrowser={async () => {
                try {
                  await api('/api/browser/start', { method: 'POST' });
                  setVncLoaded(true);
                  setVncFrameKey((k) => k + 1);
                } catch (e) {
                  message.error(`启动失败：${(e as Error).message}`);
                }
              }}
              onRestartBrowser={async () => {
                try {
                  await api('/api/browser/restart', { method: 'POST' });
                  setVncLoaded(true);
                  setVncFrameKey((k) => k + 1);
                  message.success('浏览器已重启');
                } catch (e) {
                  message.error((e as Error).message);
                }
              }}
              onReloadVnc={() => {
                setVncLoaded(true);
                setVncFrameKey((k) => k + 1);
                message.info('已重新连接实时画面');
              }}
              onNavigate={async (url) => {
                try {
                  await api('/api/browser/navigate', {
                    method: 'POST',
                    body: JSON.stringify({ url }),
                  });
                  setVncLoaded(true);
                } catch (e) {
                  message.error((e as Error).message);
                }
              }}
              onResume={() =>
                api('/api/resume', { method: 'POST' }).catch((e) => message.error((e as Error).message))
              }
              onClearLogs={() => setRunner((prev) => ({ ...prev, logs: [] }))}
              onCopyResults={handleCopyResults}
              onSelectHistoryRun={(rec) => {
                setRunner((prev) => ({ ...prev, steps: rec.steps || [] }));
                setActiveBottomTab('results');
              }}
            />
          </Splitter.Panel>
        </Splitter>
      </Content>

      <ConfigModal
        open={configModalOpen}
        config={config}
        defaults={defaults}
        saving={savingConfig}
        onCancel={() => setConfigModalOpen(false)}
        onSave={handleSaveConfig}
      />

      <HelpModal open={helpModalOpen} onClose={() => setHelpModalOpen(false)} />
    </Layout>
  );
}
