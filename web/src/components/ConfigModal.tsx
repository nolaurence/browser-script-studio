import React, { useEffect } from 'react';
import { Checkbox, Col, Divider, Form, Input, InputNumber, Modal, Row, Select, Switch, Typography } from 'antd';
import type { LlmConfig } from '../types';

const { Text } = Typography;

const ENGINE_OPTIONS = [
  { value: 'browser_use', label: 'Browser Use + 大模型（默认）' },
  { value: 'jev', label: 'Jev Ultrafast（TypeSafe，快速执行）' },
];

const PROVIDER_OPTIONS = [
  { value: 'openai', label: 'OpenAI / 兼容接口' },
  { value: 'deepseek', label: 'DeepSeek' },
  { value: 'anthropic', label: 'Anthropic (Claude)' },
  { value: 'google', label: 'Google (Gemini)' },
  { value: 'alibaba', label: '阿里百炼 (DashScope)' },
  { value: 'siliconflow', label: '硅基流动 (SiliconFlow)' },
  { value: 'moonshot', label: '月之暗面 (Moonshot)' },
  { value: 'ollama', label: '本地 Ollama' },
  { value: 'azure_openai', label: 'Azure OpenAI' },
];

const TOOL_METHOD_OPTIONS = [
  { value: 'auto', label: 'auto（推荐）' },
  { value: 'function_calling', label: 'function_calling' },
  { value: 'json_mode', label: 'json_mode' },
  { value: 'raw', label: 'raw' },
];

interface ConfigModalProps {
  open: boolean;
  config: LlmConfig | null;
  hasApiKey: boolean;
  hasJevApiKey: boolean;
  defaults: { endpoints: Record<string, string>; models: Record<string, string> };
  saving: boolean;
  onCancel: () => void;
  onSave: (values: LlmConfig) => void;
}

export const ConfigModal: React.FC<ConfigModalProps> = ({
  open,
  config,
  hasApiKey,
  hasJevApiKey,
  defaults,
  saving,
  onCancel,
  onSave,
}) => {
  const [form] = Form.useForm<LlmConfig>();
  const engine = Form.useWatch('engine', form) || 'browser_use';

  useEffect(() => {
    if (open && config) {
      form.setFieldsValue({
        engine: config.engine || 'browser_use',
        provider: config.provider || 'openai',
        model_name: config.model_name || '',
        base_url: config.base_url || '',
        api_key: '',
        clear_api_key: false,
        jev_api_key: '',
        clear_jev_api_key: false,
        jev_model: config.jev_model || 'jev-latest',
        jev_max_actions: config.jev_max_actions ?? 20,
        temperature: config.temperature ?? 0,
        tool_calling_method: config.tool_calling_method || 'auto',
        use_vision: config.use_vision !== false,
      });
    }
  }, [open, config, form]);

  const handleProviderChange = (provider: string) => {
    form.setFieldsValue({
      base_url: defaults.endpoints?.[provider] ?? '',
      model_name: defaults.models?.[provider] ?? '',
      ...(provider === 'deepseek'
        ? { use_vision: false }
        : ['openai', 'anthropic', 'google'].includes(provider)
          ? { use_vision: true }
          : {}),
    });
  };

  const textModelFields = (
    <>
      <Row gutter={12}>
        <Col span={12}>
          <Form.Item label="模型厂商 (Provider)" name="provider" rules={[{ required: true }]}>
            <Select options={PROVIDER_OPTIONS} onChange={handleProviderChange} />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item
            label="模型名称 (Model Name)"
            name="model_name"
            rules={[{ required: true, message: '请输入模型名称' }]}
          >
            <Input placeholder="如 gpt-4o / deepseek-chat" />
          </Form.Item>
        </Col>
      </Row>

      <Form.Item label="API Base URL（可填中转站地址）" name="base_url">
        <Input placeholder="https://api.openai.com/v1" />
      </Form.Item>

      <Form.Item
        label={engine === 'jev' ? '文本模型 API Key' : 'API Key'}
        name="api_key"
        extra={
          hasApiKey
            ? '已保存的 Key 出于安全考虑不会回显；留空表示保持不变'
            : engine === 'jev'
              ? 'Jev 需要填写输入框时调用该模型，保存在服务器本地 /app/data/config.json'
              : '保存在服务器本地 /app/data/config.json，保存后不会回显'
        }
      >
        <Input.Password
          placeholder={hasApiKey ? '已保存（不回显）' : 'sk-...'}
          autoComplete="new-password"
        />
      </Form.Item>

      {hasApiKey && (
        <Form.Item name="clear_api_key" valuePropName="checked" style={{ marginTop: -8 }}>
          <Checkbox>{engine === 'jev' ? '清除已保存的文本模型 API Key' : '清除已保存的 API Key'}</Checkbox>
        </Form.Item>
      )}
    </>
  );

  return (
    <Modal
      title="大模型配置（持久化保存）"
      open={open}
      onCancel={onCancel}
      onOk={() => form.submit()}
      okText="保存配置"
      cancelText="取消"
      confirmLoading={saving}
      width={560}
      styles={{ body: { maxHeight: '70vh', overflowY: 'auto' } }}
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={(values) => onSave({ ...(config ?? {}), ...values })}
        style={{ marginTop: 12 }}
      >
        <Form.Item
          label="执行引擎 (Engine)"
          name="engine"
          extra="Jev Ultrafast 会把每个 AI 步骤作为独立任务交给 TypeSafe Jev，在当前标签页内执行；需要填写输入框时由文本模型生成内容。"
        >
          <Select options={ENGINE_OPTIONS} />
        </Form.Item>

        {engine === 'jev' ? (
          <>
            <Form.Item
              label="Jev API Key"
              name="jev_api_key"
              extra={
                hasJevApiKey
                  ? '已保存的 Key 出于安全考虑不会回显；留空表示保持不变'
                  : '在 typesafe.ai 获取，保存在服务器本地 /app/data/config.json'
              }
            >
              <Input.Password
                placeholder={hasJevApiKey ? '已保存（不回显）' : 'ts-...'}
                autoComplete="new-password"
              />
            </Form.Item>

            {hasJevApiKey && (
              <Form.Item name="clear_jev_api_key" valuePropName="checked" style={{ marginTop: -8 }}>
                <Checkbox>清除已保存的 Jev API Key</Checkbox>
              </Form.Item>
            )}

            <Row gutter={12}>
              <Col span={14}>
                <Form.Item label="Jev 模型" name="jev_model">
                  <Input placeholder="jev-latest" />
                </Form.Item>
              </Col>
              <Col span={10}>
                <Form.Item label="单步最大动作数" name="jev_max_actions">
                  <InputNumber min={1} max={200} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
            </Row>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Jev 步骤执行期间不支持中途暂停；暂停/停止会在步骤之间生效。
            </Text>

            <Divider style={{ margin: '16px 0 12px' }} />
            <Text strong style={{ display: 'block', marginBottom: 12 }}>
              文本模型
            </Text>
            {textModelFields}
            <Form.Item label="温度 (Temperature)" name="temperature">
              <InputNumber min={0} max={2} step={0.1} style={{ width: '100%' }} />
            </Form.Item>
          </>
        ) : (
          <>
            {textModelFields}

            <Row gutter={12}>
              <Col span={12}>
                <Form.Item label="温度 (Temperature)" name="temperature">
                  <InputNumber min={0} max={2} step={0.1} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item label="Tool Calling 方式" name="tool_calling_method">
                  <Select options={TOOL_METHOD_OPTIONS} />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item label="启用视觉模式 (Use Vision)" name="use_vision" valuePropName="checked" style={{ marginBottom: 4 }}>
              <Switch checkedChildren="开启" unCheckedChildren="关闭" />
            </Form.Item>
            <Text type="secondary" style={{ fontSize: 12 }}>
              多模态模型（GPT-4o / Gemini / Claude）建议开启；DeepSeek 纯文本模型会自动关闭视觉防止报错。
            </Text>
          </>
        )}
      </Form>
    </Modal>
  );
};
