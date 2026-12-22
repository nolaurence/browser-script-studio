import React, { useEffect } from 'react';
import { Checkbox, Col, Form, Input, InputNumber, Modal, Row, Select, Switch, Typography } from 'antd';
import type { LlmConfig } from '../types';

const { Text } = Typography;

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
  defaults: { endpoints: Record<string, string>; models: Record<string, string> };
  saving: boolean;
  onCancel: () => void;
  onSave: (values: LlmConfig) => void;
}

export const ConfigModal: React.FC<ConfigModalProps> = ({
  open,
  config,
  hasApiKey,
  defaults,
  saving,
  onCancel,
  onSave,
}) => {
  const [form] = Form.useForm<LlmConfig>();

  useEffect(() => {
    if (open && config) {
      form.setFieldsValue({
        provider: config.provider || 'openai',
        model_name: config.model_name || '',
        base_url: config.base_url || '',
        api_key: '',
        clear_api_key: false,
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

  return (
    <Modal
      title="大模型配置（持久化保存）"
      open={open}
      onCancel={onCancel}
      onOk={() => form.submit()}
      okText="保存配置"
      cancelText="取消"
      confirmLoading={saving}
      width={540}
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={onSave}
        style={{ marginTop: 12 }}
      >
        <Row gutter={12}>
          <Col span={12}>
            <Form.Item label="模型厂商 (Provider)" name="provider" rules={[{ required: true }]}>
              <Select options={PROVIDER_OPTIONS} onChange={handleProviderChange} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item label="模型名称 (Model Name)" name="model_name" rules={[{ required: true, message: '请输入模型名称' }]}>
              <Input placeholder="如 gpt-4o / deepseek-chat" />
            </Form.Item>
          </Col>
        </Row>

        <Form.Item label="API Base URL（可填中转站地址）" name="base_url">
          <Input placeholder="https://api.openai.com/v1" />
        </Form.Item>

        <Form.Item
          label="API Key"
          name="api_key"
          extra={
            hasApiKey
              ? '已保存的 Key 出于安全考虑不会回显；留空表示保持不变'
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
            <Checkbox>清除已保存的 API Key</Checkbox>
          </Form.Item>
        )}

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
      </Form>
    </Modal>
  );
};
