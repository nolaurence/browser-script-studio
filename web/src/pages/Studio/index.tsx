import { App, Grid, Splitter } from 'antd';
import { useState } from 'react';
import { BrowserPane } from '../../components/BrowserPane';
import { ConfigModal } from '../../components/ConfigModal';
import { ScriptPane } from '../../components/ScriptPane';
import { StudioHeader } from '../../components/StudioHeader';
import { useConfig } from '../../hooks/useConfig';
import { useRunner } from '../../hooks/useRunner';
import { useScripts } from '../../hooks/useScripts';

export default function Studio() {
  const { message } = App.useApp();
  const screens = Grid.useBreakpoint();
  const scripts = useScripts();
  const settings = useConfig();
  const { runner, connected, starting, start, control, clearLogs } = useRunner();
  const [resetBeforeRun, setResetBeforeRun] = useState(false);
  const canRun = connected && runner.status === 'idle' && !starting && !!scripts.parsed && !scripts.parsing;
  const engine = settings.config?.engine || 'browser_use';
  const configReady = engine === 'jev' ? settings.hasJevApiKey && settings.hasApiKey : settings.hasApiKey;

  async function run(startStep = 0, endStep: number | null = null, reset = false) {
    try {
      await start({
        yaml: scripts.yaml,
        variables: scripts.variables,
        script_name: scripts.name.trim(),
        start_step: startStep,
        end_step: endStep,
        reset_browser: reset,
      });
    } catch (error) {
      const detail = (error as Error).message;
      message.error(detail);
      if (detail.includes('API Key')) settings.setOpen(true);
    }
  }

  return (
    <div className="studio">
      <StudioHeader
        runner={runner}
        connected={connected}
        canRun={canRun}
        starting={starting}
        hasApiKey={configReady}
        onConfigure={() => settings.setOpen(true)}
        onRun={() => run(0, null, resetBeforeRun)}
        onControl={control}
      />
      <main className="workspace">
        <Splitter layout={screens.lg === false ? 'vertical' : 'horizontal'}>
          <Splitter.Panel defaultSize="43%" min="32%" max="64%">
            <ScriptPane
              editor={scripts}
              runner={runner}
              canRun={canRun}
              resetBeforeRun={resetBeforeRun}
              onResetChange={setResetBeforeRun}
              onRun={run}
            />
          </Splitter.Panel>
          <Splitter.Panel min="36%">
            <BrowserPane
              runner={runner}
              vncUrl={settings.vncUrl}
              onResume={() => control('resume')}
              onClearLogs={clearLogs}
            />
          </Splitter.Panel>
        </Splitter>
      </main>
      <ConfigModal
        open={settings.open}
        config={settings.config}
        hasApiKey={settings.hasApiKey}
        hasJevApiKey={settings.hasJevApiKey}
        defaults={settings.defaults}
        saving={settings.saving}
        onCancel={() => settings.setOpen(false)}
        onSave={settings.save}
      />
    </div>
  );
}
