import { useEffect, useState } from 'react';
import { Alert, App, Button, Dropdown, Input, Space, Splitter, Tooltip } from 'antd';
import {
  ArrowRightOutlined,
  ClearOutlined,
  DownOutlined,
  ExpandOutlined,
  GlobalOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import { post } from '../api';
import type { RunnerState } from '../types';
import { RunOutput } from './RunOutput';

interface BrowserPaneProps {
  runner: RunnerState;
  vncUrl: string | null;
  onResume: () => void;
  onClearLogs: () => void;
}

type BrowserAction = 'start' | 'restart' | 'navigate' | 'reset';

export function BrowserPane({ runner, vncUrl, onResume, onClearLogs }: BrowserPaneProps) {
  const { message, modal } = App.useApp();
  const [address, setAddress] = useState('');
  const [action, setAction] = useState<BrowserAction>();
  const [frameKey, setFrameKey] = useState(0);
  const paused = runner.status === 'paused' || runner.status === 'waiting_human';
  const busy = runner.status !== 'idle';

  useEffect(() => {
    setAddress(runner.current_url === 'about:blank' ? '' : runner.current_url);
  }, [runner.current_url]);

  async function operate(next: BrowserAction) {
    if (action || (next === 'navigate' && !address.trim())) return;
    setAction(next);
    try {
      const route = next === 'reset' ? 'restart' : next;
      const data =
        next === 'navigate' ? { url: address.trim() } : next === 'reset' ? { clear_session: true } : undefined;
      const response = await post<{ current_url: string }>(`/api/browser/${route}`, data);
      setAddress(response.current_url === 'about:blank' ? '' : response.current_url);
      if (next === 'restart' || next === 'reset') {
        message.success(next === 'reset' ? '已清空会话并重启浏览器' : '浏览器已重启');
      }
    } catch (error) {
      message.error((error as Error).message);
    } finally {
      setAction(undefined);
    }
  }

  function confirmReset() {
    modal.confirm({
      title: '清空浏览器会话并重启？',
      content: '这会删除保存的 Cookie，当前登录状态将丢失。',
      okText: '清空并重启',
      cancelText: '取消',
      okButtonProps: { danger: true },
      onOk: () => operate('reset'),
    });
  }

  const viewer = runner.browser_ready && vncUrl;
  return (
    <section className="pane browser-pane" aria-label="浏览器与运行输出">
      <Splitter layout="vertical">
        <Splitter.Panel defaultSize="68%" min="35%">
          <div className="pane">
            <div className="toolbar main-toolbar browser-tools">
              <Space.Compact className="grow">
                <Input
                  aria-label="浏览器地址"
                  prefix={<GlobalOutlined />}
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  onPressEnter={() => operate('navigate')}
                  placeholder="输入网址，按回车跳转"
                  disabled={!!action || (busy && !paused)}
                />
                <Button
                  icon={<ArrowRightOutlined />}
                  aria-label="跳转"
                  loading={action === 'navigate'}
                  disabled={!address.trim() || !!action || (busy && !paused)}
                  onClick={() => operate('navigate')}
                />
              </Space.Compact>
              <Space.Compact>
                <Tooltip title="重启浏览器，保留已保存的 Cookie">
                  <Button
                    icon={<SyncOutlined />}
                    aria-label="重启浏览器"
                    disabled={busy || !!action}
                    loading={action === 'restart' || action === 'reset'}
                    onClick={() => operate('restart')}
                  >
                    <span className="action-label">重启浏览器</span>
                  </Button>
                </Tooltip>
                <Dropdown
                  trigger={['click']}
                  disabled={busy || !!action}
                  menu={{
                    items: [{ key: 'reset', label: '清空会话并重启', danger: true, icon: <ClearOutlined /> }],
                    onClick: confirmReset,
                  }}
                >
                  <Button disabled={busy || !!action} icon={<DownOutlined />} aria-label="更多会话操作" />
                </Dropdown>
              </Space.Compact>
              <Tooltip title="重新连接实时画面，不影响当前页面">
                <Button
                  icon={<ReloadOutlined />}
                  aria-label="刷新画面"
                  disabled={!viewer}
                  onClick={() => setFrameKey((key) => key + 1)}
                >
                  <span className="action-label">刷新画面</span>
                </Button>
              </Tooltip>
              <Tooltip title="在新标签页打开实时画面">
                <Button
                  type="text"
                  icon={<ExpandOutlined />}
                  aria-label="全屏"
                  disabled={!viewer}
                  onClick={() => vncUrl && window.open(vncUrl, '_blank', 'noopener,noreferrer')}
                />
              </Tooltip>
            </div>
            {paused && (
              <Alert
                className="takeover"
                type="warning"
                banner
                showIcon
                message={runner.waiting_message || '请在下方浏览器中完成操作，然后继续。'}
                action={
                  <Button size="small" type="primary" icon={<PlayCircleOutlined />} onClick={onResume}>
                    {runner.verification_required ? '验证完成，继续' : '继续执行'}
                  </Button>
                }
              />
            )}
            <div className="vnc-frame-wrap">
              {viewer ? (
                <iframe key={frameKey} src={viewer} title="实时浏览器" />
              ) : (
                <div className="browser-start">
                  <div className="browser-symbol">
                    <GlobalOutlined />
                  </div>
                  <strong>实时浏览器</strong>
                  <p>运行脚本时自动启动，也可以先打开浏览器手动登录。</p>
                  <Button
                    type="primary"
                    icon={<PlayCircleOutlined />}
                    loading={action === 'start' || busy}
                    disabled={!!action}
                    onClick={() => operate('start')}
                  >
                    启动实时浏览器
                  </Button>
                </div>
              )}
            </div>
          </div>
        </Splitter.Panel>
        <Splitter.Panel min="17%">
          <RunOutput runner={runner} onClearLogs={onClearLogs} />
        </Splitter.Panel>
      </Splitter>
    </section>
  );
}
