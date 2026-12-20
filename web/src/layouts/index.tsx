import { App, ConfigProvider, theme, type ThemeConfig } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { useMemo } from 'react';
import { Outlet } from 'umi';
import { ColorModeContext, useColorMode } from '../theme';

export default function StudioLayout() {
  const colorMode = useColorMode();
  const dark = colorMode.mode === 'dark';
  const config = useMemo<ThemeConfig>(
    () => ({
      algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
      cssVar: { key: 'studio-theme' },
      token: {
        fontSize: 13,
        fontFamily:
          'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif',
      },
      components: {
        Card: { bodyPaddingSM: 12, headerPaddingSM: 12 },
        Tabs: { horizontalMargin: '0', horizontalItemGutter: 22 },
      },
    }),
    [dark],
  );

  return (
    <ColorModeContext.Provider value={colorMode}>
      <ConfigProvider locale={zhCN} theme={config} button={{ autoInsertSpace: false }}>
        <App>
          <Outlet />
        </App>
      </ConfigProvider>
    </ColorModeContext.Provider>
  );
}
