import React from 'react';
import { Button, Card, Empty, Space, Switch, Tag, Tooltip, Typography } from 'antd';
import {
  CaretRightOutlined,
  CheckCircleFilled,
  CloseCircleFilled,
  FastForwardOutlined,
  LoadingOutlined,
  PauseCircleFilled,
} from '@ant-design/icons';
import type { StepItem, StepKind, StepStatus } from '../types';

const { Text, Paragraph } = Typography;

interface StepListProps {
  steps: StepItem[];
  isBusy: boolean;
  resetBrowser: boolean;
  onResetBrowserChange: (checked: boolean) => void;
  onRunOne: (index: number) => void;
  onRunFrom: (index: number) => void;
}

const KIND_META: Record<StepKind, { label: string; color: string }> = {
  prompt: { label: 'AI Prompt', color: 'volcano' },
  goto: { label: '打开网址', color: 'blue' },
  wait: { label: '等待', color: 'default' },
  pause: { label: '人工接管', color: 'gold' },
};

function statusBorderColor(status?: StepStatus): string {
  switch (status) {
    case 'running':
      return '#4f8cff';
    case 'waiting_human':
      return '#f59e0b';
    case 'success':
      return 'rgba(34, 197, 94, 0.45)';
    case 'failed':
      return 'rgba(239, 68, 68, 0.6)';
    default:
      return '#262c3a';
  }
}

function renderStatusIcon(status: StepStatus | undefined, index: number) {
  if (status === 'running') return <LoadingOutlined style={{ color: '#4f8cff', fontSize: 15 }} />;
  if (status === 'success') return <CheckCircleFilled style={{ color: '#22c55e', fontSize: 15 }} />;
  if (status === 'failed') return <CloseCircleFilled style={{ color: '#ef4444', fontSize: 15 }} />;
  if (status === 'waiting_human') return <PauseCircleFilled style={{ color: '#f59e0b', fontSize: 15 }} />;
  return (
    <Tag style={{ margin: 0, minWidth: 22, textAlign: 'center', fontWeight: 700 }}>
      {index + 1}
    </Tag>
  );
}

export const StepList: React.FC<StepListProps> = ({
  steps,
  isBusy,
  resetBrowser,
  onResetBrowserChange,
  onRunOne,
  onRunFrom,
}) => {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
      <div
        style={{
          padding: '7px 12px',
          borderBottom: '1px solid #262c3a',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          background: '#141821',
          flexShrink: 0,
        }}
      >
        <Text strong style={{ fontSize: 12.5 }}>
          步骤流水线（{steps.length} 步）
        </Text>
        <Space size={6}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            运行全部前重置浏览器
          </Text>
          <Switch size="small" checked={resetBrowser} onChange={onResetBrowserChange} />
        </Space>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '10px 12px' }}>
        {!steps.length ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="在上方编写 YAML 步骤列表后，这里会自动展示可执行的多步卡片"
            style={{ marginTop: 32 }}
          />
        ) : (
          <Space direction="vertical" size={8} style={{ width: '100%' }}>
            {steps.map((st, idx) => {
              const meta = KIND_META[st.kind] || KIND_META.prompt;
              const lastThought = st.thoughts?.length ? st.thoughts[st.thoughts.length - 1] : null;
              const status = st.status || 'pending';

              return (
                <Card
                  key={`${idx}-${st.kind}-${st.title}`}
                  size="small"
                  style={{
                    borderColor: statusBorderColor(status),
                    opacity: st.disabled ? 0.5 : 1,
                    background:
                      status === 'running'
                        ? 'rgba(79, 140, 255, 0.08)'
                        : status === 'waiting_human'
                          ? 'rgba(245, 158, 11, 0.09)'
                          : status === 'failed'
                            ? 'rgba(239, 68, 68, 0.07)'
                            : '#171b24',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, minWidth: 0, flex: 1 }}>
                      <div style={{ marginTop: 2, flexShrink: 0 }}>{renderStatusIcon(status, idx)}</div>
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <Space size={6} wrap style={{ marginBottom: 4 }}>
                          <Tag color={meta.color} style={{ margin: 0, fontSize: 11 }}>
                            {meta.label}
                          </Tag>
                          {st.kind === 'prompt' && (
                            <Text type="secondary" style={{ fontSize: 11, fontFamily: 'var(--mono)' }}>
                              max:{st.max_steps}
                            </Text>
                          )}
                          {st.duration != null && (
                            <Text type="secondary" style={{ fontSize: 11, fontFamily: 'var(--mono)' }}>
                              {st.duration}s {st.actions_count ? `· ${st.actions_count} 步动作` : ''}
                            </Text>
                          )}
                          {status === 'running' && (
                            <Text style={{ fontSize: 11, color: '#93c5fd' }}>
                              执行中{st.actions_count ? `（第 ${st.actions_count} 步）` : '...'}
                            </Text>
                          )}
                        </Space>
                        <div style={{ fontSize: 12.5, lineHeight: 1.45, wordBreak: 'break-word' }}>
                          {st.title}
                        </div>
                      </div>
                    </div>

                    <Space size={4} style={{ flexShrink: 0 }}>
                      <Tooltip title={`仅运行第 ${idx + 1} 步`}>
                        <Button
                          size="small"
                          icon={<CaretRightOutlined />}
                          disabled={isBusy}
                          onClick={() => onRunOne(idx)}
                        />
                      </Tooltip>
                      <Tooltip title={`从第 ${idx + 1} 步继续向后运行`}>
                        <Button
                          size="small"
                          icon={<FastForwardOutlined />}
                          disabled={isBusy}
                          onClick={() => onRunFrom(idx)}
                        />
                      </Tooltip>
                    </Space>
                  </div>

                  {st.error && (
                    <div style={{ marginTop: 8, paddingTop: 6, borderTop: '1px dashed #2e3648' }}>
                      <Text type="danger" style={{ fontSize: 12, whiteSpace: 'pre-wrap' }}>
                        错误：{st.error}
                      </Text>
                    </div>
                  )}

                  {!st.error && st.result && (
                    <div style={{ marginTop: 8, paddingTop: 6, borderTop: '1px dashed #2e3648' }}>
                      <Paragraph
                        style={{ margin: 0, fontSize: 12, whiteSpace: 'pre-wrap', color: '#c8d0e0' }}
                        ellipsis={{ rows: 4, expandable: true, symbol: '展开' }}
                      >
                        {st.result}
                      </Paragraph>
                    </div>
                  )}

                  {!st.error && !st.result && status === 'running' && lastThought?.goal && (
                    <div style={{ marginTop: 8, paddingTop: 6, borderTop: '1px dashed #2e3648' }}>
                      <Text type="secondary" style={{ fontSize: 11.5, fontFamily: 'var(--mono)' }}>
                        当前思考：{lastThought.goal}
                      </Text>
                    </div>
                  )}
                </Card>
              );
            })}
          </Space>
        )}
      </div>
    </div>
  );
};
