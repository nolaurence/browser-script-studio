import React, { useMemo, useRef } from 'react';
import { Alert, Button, Space, Tooltip, Typography } from 'antd';
import {
  ClockCircleOutlined,
  DownloadOutlined,
  GlobalOutlined,
  PauseCircleOutlined,
  RobotOutlined,
} from '@ant-design/icons';

const { Text } = Typography;

interface YamlEditorProps {
  value: string;
  onChange: (next: string) => void;
  onSave: () => void;
  onExport: () => void;
  parseError: string | null;
  stepsCount: number;
}

const SNIPPETS: Record<'prompt' | 'goto' | 'pause' | 'wait', string> = {
  prompt: '\n  - 在当前页面中执行目标操作并提取结果',
  goto: '\n  - goto: https://example.com',
  pause: '\n  - pause: 请在右侧浏览器手动完成登录后点击继续',
  wait: '\n  - wait: 2',
};

export const YamlEditor: React.FC<YamlEditorProps> = ({
  value,
  onChange,
  onSave,
  onExport,
  parseError,
  stepsCount,
}) => {
  const gutterRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const lineNumbers = useMemo(() => {
    const count = Math.max(1, value.split('\n').length);
    return Array.from({ length: count }, (_, i) => i + 1).join('\n');
  }, [value]);

  const handleScroll = () => {
    if (gutterRef.current && textareaRef.current) {
      gutterRef.current.scrollTop = textareaRef.current.scrollTop;
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Tab') {
      e.preventDefault();
      const el = e.currentTarget;
      const start = el.selectionStart;
      const end = el.selectionEnd;
      const next = value.slice(0, start) + '  ' + value.slice(end);
      onChange(next);
      requestAnimationFrame(() => {
        el.selectionStart = el.selectionEnd = start + 2;
      });
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault();
      onSave();
    }
  };

  const insertSnippet = (kind: keyof typeof SNIPPETS) => {
    const isPlainList = value.trimStart().startsWith('-');
    const raw = SNIPPETS[kind];
    const snippet = isPlainList ? raw.replace('\n  -', '\n-') : raw;
    onChange(value.replace(/\s+$/, '') + snippet + '\n');
    textareaRef.current?.focus();
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
      <div
        style={{
          padding: '6px 12px',
          background: '#171b24',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          flexWrap: 'wrap',
        }}
      >
        <Space size={6} wrap>
          <Text type="secondary" strong style={{ fontSize: 12 }}>
            YAML 多步脚本
          </Text>
          <Button size="small" icon={<RobotOutlined />} onClick={() => insertSnippet('prompt')}>
            Prompt
          </Button>
          <Button size="small" icon={<GlobalOutlined />} onClick={() => insertSnippet('goto')}>
            打开网址
          </Button>
          <Button size="small" icon={<PauseCircleOutlined />} onClick={() => insertSnippet('pause')}>
            人工接管
          </Button>
          <Button size="small" icon={<ClockCircleOutlined />} onClick={() => insertSnippet('wait')}>
            等待
          </Button>
        </Space>

        <Tooltip title="导出为本地 .yaml 文件">
          <Button size="small" type="text" icon={<DownloadOutlined />} onClick={onExport}>
            导出 .yaml
          </Button>
        </Tooltip>
      </div>

      <div className="yaml-editor-box">
        <div className="yaml-line-numbers" ref={gutterRef}>
          {lineNumbers}
        </div>
        <textarea
          ref={textareaRef}
          className="yaml-textarea"
          spellCheck={false}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onScroll={handleScroll}
          onKeyDown={handleKeyDown}
          placeholder={`- 打开 https://example.com\n- 提取页面标题和主要内容`}
        />
      </div>

      <div style={{ padding: '6px 10px', background: '#11141b' }}>
        {parseError ? (
          <Alert type="error" showIcon banner message={parseError} style={{ padding: '4px 10px', borderRadius: 6 }} />
        ) : (
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '0 2px' }}>
            <Text type="success" style={{ fontSize: 12 }}>
              ✓ 解析成功：共 {stepsCount} 个步骤
            </Text>
            <Text type="secondary" style={{ fontSize: 11.5 }}>
              支持 Tab 缩进 · Ctrl+S 保存
            </Text>
          </div>
        )}
      </div>
    </div>
  );
};
