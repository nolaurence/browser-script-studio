import '@ant-design/v5-patch-for-react-19';
import React from 'react';
import ReactDOM from 'react-dom/client';
import { App as AntdApp, ConfigProvider, theme } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import App from './App';
import './index.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: theme.darkAlgorithm,
        token: {
          colorPrimary: '#ff4f40',
          colorBgBase: '#0a0c10',
          colorBgContainer: '#141821',
          colorBgElevated: '#1a1f2b',
          colorBorder: '#262c3a',
          colorBorderSecondary: '#202634',
          borderRadius: 6,
          fontSize: 13,
        },
        components: {
          Card: {
            bodyPadding: 10,
            headerPadding: 10,
          },
          Tabs: {
            horizontalMargin: '0',
          },
        },
      }}
    >
      <AntdApp>
        <App />
      </AntdApp>
    </ConfigProvider>
  </React.StrictMode>,
);
