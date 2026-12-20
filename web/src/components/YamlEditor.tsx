import React, { useMemo, useRef } from 'react';
import { Button, Tooltip, Typography } from 'antd';
import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  CloseCircleOutlined,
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
  parsing: boolean;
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
  parsing,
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
    const firstLine = value.split('\n').find((line) => line.trim() && !line.trim().startsWith('#'));
    const isPlainList = !firstLine || firstLine.trimStart().startsWith('-');
    const raw = SNIPPETS[kind];
    const snippet = isPlainList ? raw.replace('\n  -', '\n-') : raw;
    onChange(value.replace(/\s+$/, '') + snippet + '\n');
    textareaRef.current?.focus();
  };

  return (
    <section className="pane editor-pane" aria-label="YAML 编辑器">
      <div className="toolbar editor-toolbar">
        <Text strong>YAML</Text>
        <Button type="text" size="small" icon={<RobotOutlined />} onClick={() => insertSnippet('prompt')}>
          Prompt
        </Button>
        <Button type="text" size="small" icon={<GlobalOutlined />} onClick={() => insertSnippet('goto')}>
          打开网址
        </Button>
        <Button type="text" size="small" icon={<PauseCircleOutlined />} onClick={() => insertSnippet('pause')}>
          人工接管
        </Button>
        <Button type="text" size="small" icon={<ClockCircleOutlined />} onClick={() => insertSnippet('wait')}>
          等待
        </Button>
        <Tooltip title="导出为本地 .yaml 文件">
          <Button
            className="export-yaml"
            size="small"
            type="text"
            aria-label="导出 YAML"
            icon={<DownloadOutlined />}
            onClick={onExport}
          />
        </Tooltip>
      </div>

      <div className="yaml-editor-box">
        <div className="yaml-line-numbers" aria-hidden="true" ref={gutterRef}>
          {lineNumbers}
        </div>
        <textarea
          ref={textareaRef}
          className="yaml-textarea"
          aria-label="YAML 脚本"
          spellCheck={false}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onScroll={handleScroll}
          onKeyDown={handleKeyDown}
          placeholder={`- 打开 https://example.com\n- 提取页面标题和主要内容`}
        />
      </div>

      <div className="editor-footer" role="status">
        {parsing ? (
          <Text type="secondary">正在解析…</Text>
        ) : parseError ? (
          <Text type="danger">
            <CloseCircleOutlined /> {parseError}
          </Text>
        ) : (
          <Text type="success">
            <CheckCircleOutlined /> 解析成功 · {stepsCount} 个步骤
          </Text>
        )}
        {!parseError && (
          <Text type="secondary" className="shortcuts">
            Tab 缩进 · Ctrl+S 保存
          </Text>
        )}
      </div>
    </section>
  );
};
