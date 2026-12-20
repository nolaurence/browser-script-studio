import { useEffect, useRef, useState } from 'react';
import { App, Button, Card, Empty, Space, Tabs, Tag, Tooltip, Typography } from 'antd';
import { ClearOutlined, CopyOutlined, HistoryOutlined } from '@ant-design/icons';
import { api, formatTime } from '../api';
import type { RunRecord, RunnerState } from '../types';

const statuses: Record<string, [string, string]> = {
  success: ['成功', 'success'],
  failed: ['失败', 'error'],
  stopped: ['已停止', 'default'],
};

interface RunOutputProps {
  runner: RunnerState;
  onClearLogs: () => void;
}

export function RunOutput({ runner, onClearLogs }: RunOutputProps) {
  const { message } = App.useApp();
  const [tab, setTab] = useState('logs');
  const [history, setHistory] = useState<RunRecord[]>([]);
  const [selected, setSelected] = useState<RunRecord | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const results = (selected?.steps ?? runner.steps).filter((step) => step.result || step.error);

  useEffect(() => {
    if (runner.run_id) {
      setTab('logs');
      setSelected(null);
    }
  }, [runner.run_id]);

  useEffect(() => {
    if (tab !== 'history') return;
    const controller = new AbortController();
    api<{ runs: RunRecord[] }>('/api/runs', { signal: controller.signal })
      .then(({ runs }) => setHistory(runs))
      .catch((error) => {
        if (!controller.signal.aborted) message.error(`加载历史失败：${error.message}`);
      });
    return () => controller.abort();
  }, [tab, runner.status, message]);

  useEffect(() => {
    const panel = scrollRef.current;
    if (tab === 'logs' && panel) panel.scrollTop = panel.scrollHeight;
  }, [runner.logs, tab]);

  async function copyResults() {
    const text = results
      .map(
        (step) =>
          `### 第 ${step.index + 1} 步：${step.title}\n${step.error ? '错误：' + step.error : step.result}`,
      )
      .join('\n\n');
    try {
      await navigator.clipboard.writeText(text);
      message.success('已复制全部步骤结果');
    } catch {
      message.error('无法写入剪贴板，请在结果面板手动复制');
    }
  }

  return (
    <section className="pane output-pane" aria-label="运行输出">
      <Tabs
        size="small"
        activeKey={tab}
        onChange={(key) => {
          setSelected(null);
          setTab(key);
        }}
        tabBarExtraContent={
          <Space size={2}>
            <Tooltip title="复制结果">
              <Button
                size="small"
                type="text"
                icon={<CopyOutlined />}
                aria-label="复制结果"
                disabled={!results.length}
                onClick={copyResults}
              >
                <span className="action-label">复制结果</span>
              </Button>
            </Tooltip>
            <Tooltip title="清空日志">
              <Button
                size="small"
                type="text"
                icon={<ClearOutlined />}
                aria-label="清空日志"
                disabled={!runner.logs.length}
                onClick={onClearLogs}
              >
                <span className="action-label">清空日志</span>
              </Button>
            </Tooltip>
          </Space>
        }
        items={[
          {
            key: 'logs',
            label: (
              <>
                实时日志 <span className="count">{runner.logs.length}</span>
              </>
            ),
          },
          {
            key: 'results',
            label: (
              <>
                步骤结果 <span className="count">{results.length}</span>
              </>
            ),
          },
          { key: 'history', label: '运行历史' },
        ]}
      />
      <div className="scrollable output-body" key={tab} ref={scrollRef}>
        {tab === 'logs' &&
          (runner.logs.length ? (
            runner.logs.map((log, i) => (
              <div key={`${log.ts}-${i}`} className="log-line">
                <time>{formatTime(log.ts)}</time>
                <span className={`log-${log.level}`}>{log.message}</span>
              </div>
            ))
          ) : (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="运行脚本后，日志会实时显示在这里" />
          ))}
        {tab === 'results' && (
          <>
            {selected && (
              <div className="history-caption">
                <HistoryOutlined /> {selected.script_name} · {formatTime(selected.started_at)}
                <Button type="link" size="small" onClick={() => setSelected(null)}>
                  返回当前结果
                </Button>
              </div>
            )}
            {results.length ? (
              results.map((step) => (
                <Card
                  key={step.index}
                  size="small"
                  title={`第 ${step.index + 1} 步 · ${step.title}`}
                  extra={
                    step.duration != null && (
                      <Typography.Text type="secondary">{step.duration}s</Typography.Text>
                    )
                  }
                >
                  <pre className="code-pre">{step.error ? `失败：${step.error}` : step.result}</pre>
                </Card>
              ))
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无步骤结果" />
            )}
          </>
        )}
        {tab === 'history' &&
          (history.length ? (
            history.map((run) => {
              const [label, color] = statuses[run.status] ?? [run.status, 'default'];
              return (
                <button
                  type="button"
                  key={run.run_id}
                  className="history-row"
                  onClick={() => {
                    setSelected(run);
                    setTab('results');
                  }}
                >
                  <strong className="grow">{run.script_name || '未命名脚本'}</strong>
                  <span>
                    {formatTime(run.started_at)} · {run.duration}s
                  </span>
                  <Tag color={color}>{label}</Tag>
                </button>
              );
            })
          ) : (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无运行历史" />
          ))}
      </div>
    </section>
  );
}
