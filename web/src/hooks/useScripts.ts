import { App } from 'antd';
import { useCallback, useEffect, useState } from 'react';
import { api, post } from '../api';
import type { ParsedScript, ScriptItem } from '../types';

const newScript = {
  name: '新建多步脚本',
  yaml: 'name: 新建多步脚本\nvariables:\n  keyword: AI\nsteps:\n  - goto: https://example.com\n  - 提取页面标题和正文内容\n',
};

export function useScripts() {
  const { message } = App.useApp();
  const [scripts, setScripts] = useState<ScriptItem[]>([]);
  const [id, setId] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [yaml, setYaml] = useState('');
  const [variables, setVariables] = useState<Record<string, string>>({});
  const [parsed, setParsed] = useState<ParsedScript | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [parsing, setParsing] = useState(true);
  const [saving, setSaving] = useState(false);

  const select = useCallback((item: Pick<ScriptItem, 'name' | 'yaml'> & { id?: string }) => {
    setId(item.id ?? null);
    setName(item.name);
    setYaml(item.yaml);
    setVariables({});
    setParsed(null);
    setParseError(null);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    api<{ scripts: ScriptItem[] }>('/api/scripts', { signal: controller.signal })
      .then(({ scripts }) => {
        setScripts(scripts);
        select(scripts[0] ?? newScript);
      })
      .catch((error) => {
        if (!controller.signal.aborted) message.error(error.message);
      });
    return () => controller.abort();
  }, [message, select]);

  useEffect(() => {
    const controller = new AbortController();
    setParsing(true);
    const timer = window.setTimeout(async () => {
      try {
        const response = await post<{ ok: boolean; parsed?: ParsedScript; error?: string }>(
          '/api/parse',
          { yaml, name, variables },
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setParsed(response.parsed ?? null);
        setParseError(response.ok ? null : response.error || 'YAML 解析失败');
      } catch (error) {
        if (controller.signal.aborted) return;
        setParsed(null);
        setParseError((error as Error).message);
      } finally {
        if (!controller.signal.aborted) setParsing(false);
      }
    }, 240);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [yaml, name, variables]);

  async function save() {
    if (saving) return;
    setSaving(true);
    try {
      const { script } = await post<{ script: ScriptItem }>('/api/scripts', {
        id,
        name: name.trim() || '未命名脚本',
        yaml,
      });
      setScripts((prev) => [script, ...prev.filter((s) => s.id !== script.id)]);
      setId(script.id);
      message.success('脚本已保存');
    } catch (error) {
      message.error(`保存失败：${(error as Error).message}`);
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!id) return;
    try {
      await api(`/api/scripts/${encodeURIComponent(id)}`, { method: 'DELETE' });
      const remaining = scripts.filter((s) => s.id !== id);
      setScripts(remaining);
      select(remaining[0] ?? newScript);
      message.success('脚本已删除');
    } catch (error) {
      message.error((error as Error).message);
    }
  }

  function exportYaml() {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([yaml], { type: 'text/yaml;charset=utf-8' }));
    link.download = `${name.trim() || 'script'}.yaml`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  return {
    scripts,
    id,
    name,
    yaml,
    variables,
    parsed,
    parseError,
    parsing,
    saving,
    setName,
    setYaml,
    select,
    save,
    remove,
    exportYaml,
    create: () => select(newScript),
    setVariable: (key: string, value: string) => setVariables((prev) => ({ ...prev, [key]: value })),
  };
}

export type ScriptEditor = ReturnType<typeof useScripts>;
