import React from 'react';
import { Modal, Space, Typography } from 'antd';

const { Paragraph, Text } = Typography;

interface HelpModalProps {
  open: boolean;
  onClose: () => void;
}

export const HelpModal: React.FC<HelpModalProps> = ({ open, onClose }) => {
  return (
    <Modal
      title="YAML 多步脚本语法说明"
      open={open}
      onCancel={onClose}
      onOk={onClose}
      okText="知道了"
      cancelButtonProps={{ style: { display: 'none' } }}
      width={600}
    >
      <Space direction="vertical" size="middle" style={{ width: '100%', marginTop: 8 }}>
        <div>
          <Paragraph strong style={{ marginBottom: 6 }}>
            方式 1：极简纯列表（每一项就是一个独立的 AI Prompt 步骤）
          </Paragraph>
          <pre className="code-pre">{`- 打开 https://news.ycombinator.com
- 找到前 3 条热门帖子，提取标题和链接
- 点开第 1 条并用中文总结核心内容`}</pre>
        </div>

        <div>
          <Paragraph strong style={{ marginBottom: 6 }}>
            方式 2：带变量与快捷步骤（所有步骤共享同一个浏览器标签页和登录态）
          </Paragraph>
          <pre className="code-pre">{`name: 业务自动化示例
variables:
  keyword: browser-use
steps:
  - goto: https://github.com            # 0 Token 确定性跳转
  - pause: 请在右侧手动登录，完成后点继续  # 人工接管点
  - wait: 2                             # 等待 2 秒
  - prompt: 搜索 {{keyword}} 并总结第一个项目
    max_steps: 12                       # 可选：单步最大动作数`}</pre>
        </div>

        <Text type="secondary" style={{ fontSize: 12 }}>
          遇到 Cloudflare 验证页时，脚本会暂停。请在实时浏览器中完成验证，再点击「继续执行」。验证期间无需重启浏览器。
          可用步骤旁的按钮单独运行该步，或从该步开始续跑。
        </Text>
      </Space>
    </Modal>
  );
};
