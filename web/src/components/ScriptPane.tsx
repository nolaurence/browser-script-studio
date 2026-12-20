import { useState } from 'react';
import { Button, Dropdown, Input, Popconfirm, Segmented, Splitter, Tooltip } from 'antd';
import {
  DeleteOutlined,
  DownOutlined,
  EditOutlined,
  FolderOpenOutlined,
  PlusOutlined,
  QuestionCircleOutlined,
  SaveOutlined,
} from '@ant-design/icons';
import type { ScriptEditor } from '../hooks/useScripts';
import type { RunnerState, StepItem } from '../types';
import { HelpModal } from './HelpModal';
import { StepList } from './StepList';
import { YamlEditor } from './YamlEditor';

interface ScriptPaneProps {
  editor: ScriptEditor;
  runner: RunnerState;
  canRun: boolean;
  resetBeforeRun: boolean;
  onResetChange: (reset: boolean) => void;
  onRun: (start: number, end: number | null) => void;
}

function mergeSteps(steps: StepItem[], live: StepItem[]): StepItem[] {
  return steps.map((step, index) => {
    const current = live[index];
    if (
      current &&
      current.kind === step.kind &&
      current.title === step.title &&
      current.prompt === step.prompt &&
      current.url === step.url &&
      current.disabled === step.disabled
    ) {
      return { ...step, ...current };
    }
    return { ...step, status: step.disabled ? 'skipped' : 'pending' };
  });
}

export function ScriptPane({ editor, runner, canRun, resetBeforeRun, onResetChange, onRun }: ScriptPaneProps) {
  const [view, setView] = useState('split');
  const [helpOpen, setHelpOpen] = useState(false);
  const variables = Object.entries(editor.parsed?.variables ?? {});
  const steps = mergeSteps(editor.parsed?.steps ?? [], runner.steps);
  const yamlEditor = (
    <YamlEditor
      value={editor.yaml}
      onChange={editor.setYaml}
      onSave={editor.save}
      onExport={editor.exportYaml}
      parseError={editor.parseError}
      parsing={editor.parsing}
      stepsCount={steps.length}
    />
  );
  const pipeline = (
    <StepList
      steps={steps}
      isBusy={!canRun}
      resetBrowser={resetBeforeRun}
      onResetBrowserChange={onResetChange}
      onRunOne={(index) => onRun(index, index)}
      onRunFrom={(index) => onRun(index, null)}
    />
  );

  return (
    <section className="pane script-pane" aria-label="脚本工作区">
      <div className="toolbar main-toolbar script-tools">
        <Dropdown
          trigger={['click']}
          disabled={!editor.scripts.length || editor.saving}
          menu={{
            selectable: true,
            style: { maxHeight: '65vh', maxWidth: '90vw', overflow: 'auto' },
            selectedKeys: editor.id ? [editor.id] : [],
            items: editor.scripts.map(({ id, name }) => ({ key: id, label: name })),
            onClick: ({ key }) => {
              const script = editor.scripts.find((item) => item.id === key);
              if (script) editor.select(script);
            },
          }}
        >
          <Button
            type="text"
            aria-label="脚本库"
            icon={<FolderOpenOutlined />}
            disabled={!editor.scripts.length || editor.saving}
          >
            <span className="action-label">脚本库</span>
            <DownOutlined />
          </Button>
        </Dropdown>
        <Input
          className="grow"
          aria-label="脚本名称"
          title={editor.name}
          variant="borderless"
          prefix={<EditOutlined />}
          placeholder="输入脚本名称"
          value={editor.name}
          onChange={(event) => editor.setName(event.target.value)}
        />
        <Button icon={<PlusOutlined />} aria-label="新建" onClick={editor.create} disabled={editor.saving}>
          <span className="action-label">新建</span>
        </Button>
        <Button icon={<SaveOutlined />} aria-label="保存" loading={editor.saving} onClick={editor.save}>
          <span className="action-label">保存</span>
        </Button>
        <Popconfirm
          title="确定删除当前脚本吗？"
          okText="删除"
          okButtonProps={{ danger: true }}
          cancelText="取消"
          disabled={!editor.id || editor.saving}
          onConfirm={editor.remove}
        >
          <Button
            type="text"
            danger
            aria-label="删除脚本"
            icon={<DeleteOutlined />}
            disabled={!editor.id || editor.saving}
          />
        </Popconfirm>
      </div>
      <div className="toolbar script-meta">
        <div className="variables">
          {variables.length > 0 ? (
            variables.map(([key, value]) => (
              <Input
                key={key}
                aria-label={`变量 ${key}`}
                size="small"
                prefix={<code>{`{{${key}}}`}</code>}
                value={editor.variables[key] ?? value}
                onChange={(event) => editor.setVariable(key, event.target.value)}
              />
            ))
          ) : (
            <span>编辑视图</span>
          )}
        </div>
        <Segmented
          size="small"
          value={view}
          onChange={setView}
          options={[
            { label: '分屏', value: 'split' },
            { label: '仅 YAML', value: 'yaml' },
            { label: '仅步骤', value: 'steps' },
          ]}
        />
        <Tooltip title="YAML 语法示例">
          <Button
            type="text"
            size="small"
            aria-label="YAML 语法示例"
            icon={<QuestionCircleOutlined />}
            onClick={() => setHelpOpen(true)}
          />
        </Tooltip>
      </div>
      <div className="grow">
        {view === 'split' ? (
          <Splitter layout="vertical">
            <Splitter.Panel defaultSize="49%" min="26%">
              {yamlEditor}
            </Splitter.Panel>
            <Splitter.Panel min="24%">{pipeline}</Splitter.Panel>
          </Splitter>
        ) : view === 'yaml' ? (
          yamlEditor
        ) : (
          pipeline
        )}
      </div>
      <HelpModal open={helpOpen} onClose={() => setHelpOpen(false)} />
    </section>
  );
}
