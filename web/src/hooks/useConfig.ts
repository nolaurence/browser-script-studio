import { App } from 'antd';
import { useEffect, useState } from 'react';
import { api, buildVncUrl } from '../api';
import type { ConfigResponse, LlmConfig } from '../types';

export function useConfig() {
  const { message } = App.useApp();
  const [settings, setSettings] = useState<Partial<ConfigResponse>>();
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    api<ConfigResponse>('/api/config', { signal: controller.signal })
      .then(setSettings)
      .catch((error) => {
        if (controller.signal.aborted) return;
        setSettings({});
        message.error(error.message);
      });
    return () => controller.abort();
  }, [message]);

  async function save(values: LlmConfig) {
    setSaving(true);
    try {
      const response = await api<Pick<ConfigResponse, 'config' | 'has_api_key' | 'has_jev_api_key'>>('/api/config', {
        method: 'PUT',
        body: JSON.stringify(values),
      });
      setSettings((prev) => ({ ...prev, ...response }));
      setOpen(false);
      message.success('模型配置已保存');
    } catch (error) {
      message.error(`保存配置失败：${(error as Error).message}`);
    } finally {
      setSaving(false);
    }
  }

  return {
    open,
    setOpen,
    saving,
    save,
    config: settings?.config ?? null,
    defaults: settings?.defaults ?? { endpoints: {}, models: {} },
    hasApiKey: settings?.has_api_key ?? false,
    hasJevApiKey: settings?.has_jev_api_key ?? false,
    vncUrl: settings ? buildVncUrl(settings.vnc_password) : null,
  };
}
