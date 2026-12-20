import { Button, Empty, Space, Switch, Tag, Tooltip, Typography } from 'antd';
import {
  CaretRightOutlined,
  CheckCircleFilled,
  CloseCircleFilled,
  FastForwardOutlined,
  LoadingOutlined,
  OrderedListOutlined,
  PauseCircleFilled,
  StopOutlined,
} from '@ant-design/icons';
import type { StepItem, StepKind, StepStatus } from '../types';

interface StepListProps {
  steps: StepItem[];
  isBusy: boolean;
  resetBrowser: boolean;
  onResetBrowserChange: (checked: boolean) => void;
  onRunOne: (index: number) => void;
  onRunFrom: (index: number) => void;
}

const kinds: Record<StepKind, { label: string; color: string }> = {
  prompt: { label: 'AI Prompt', color: 'processing' },
  goto: { label: '打开网址', color: 'cyan' },
  wait: { label: '等待', color: 'default' },
  pause: { label: '人工接管', color: 'gold' },
};

function stepIcon(status: StepStatus, number: number) {
  switch (status) {
    case 'running':
      return <LoadingOutlined aria-label="执行中" />;
    case 'success':
      return <CheckCircleFilled aria-label="已完成" />;
    case 'failed':
      return <CloseCircleFilled aria-label="失败" />;
    case 'waiting_human':
      return <PauseCircleFilled aria-label="等待人工接管" />;
    case 'stopped':
      return <StopOutlined aria-label="已停止" />;
    default:
      return number;
  }
}

export function StepList({
  steps,
  isBusy,
  resetBrowser,
  onResetBrowserChange,
  onRunOne,
  onRunFrom,
}: StepListProps) {
  return (
    <section className="pane pipeline" aria-label="步骤流水线">
      <div className="toolbar steps-toolbar">
        <strong>
          <OrderedListOutlined /> 步骤流水线 <span className="count">{steps.length}</span>
        </strong>
        <Tooltip title="开启后，运行全部会先清空浏览器 Cookie 和登录状态。单步和续跑沿用当前会话。">
          <label>
            运行前重置浏览器{' '}
            <Switch
              size="small"
              checked={resetBrowser}
              aria-label="运行全部前重置浏览器"
              onChange={onResetBrowserChange}
            />
          </label>
        </Tooltip>
      </div>
      <div className="steps-list scrollable">
        {!steps.length && (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="解析 YAML 后将在这里显示步骤" />
        )}
        {steps.map((step) => {
          const { index, kind, status = 'pending' } = step;
          const goal = step.thoughts?.at(-1)?.goal;
          const number = index + 1;
          return (
            <article key={index} className={`step-card step-${status}`}>
              <div className="step-index">{stepIcon(status, number)}</div>
              <div className="grow">
                <div className="step-meta">
                  <Tag color={kinds[kind].color}>{kinds[kind].label}</Tag>
                  {kind === 'prompt' && <span>最多 {step.max_steps} 步</span>}
                  {step.duration != null && (
                    <span>
                      {step.duration}s · {step.actions_count} 次操作
                    </span>
                  )}
                  {status === 'running' && (
                    <span>执行中{step.actions_count ? ` · 子步 ${step.actions_count}` : ''}</span>
                  )}
                  {status === 'waiting_human' && <span>等待人工接管</span>}
                  {status === 'skipped' && <span>已跳过</span>}
                </div>
                <div className="step-title">{step.title}</div>
              </div>
              <Space size={4}>
                <Tooltip title={`仅运行第 ${number} 步`}>
                  <Button
                    size="small"
                    icon={<CaretRightOutlined />}
                    disabled={isBusy || step.disabled}
                    aria-label={`仅运行第 ${number} 步`}
                    onClick={() => onRunOne(index)}
                  />
                </Tooltip>
                <Tooltip title={`从第 ${number} 步继续向后运行`}>
                  <Button
                    size="small"
                    icon={<FastForwardOutlined />}
                    disabled={isBusy}
                    aria-label={`从第 ${number} 步续跑`}
                    onClick={() => onRunFrom(index)}
                  />
                </Tooltip>
              </Space>
              {(step.error || step.result || (status === 'running' && goal)) && (
                <Typography.Paragraph
                  className="step-detail"
                  type={step.error ? 'danger' : 'secondary'}
                  ellipsis={{ rows: 4, expandable: true, symbol: '展开' }}
                >
                  {step.error ? `错误：${step.error}` : step.result || `当前目标：${goal}`}
                </Typography.Paragraph>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}
