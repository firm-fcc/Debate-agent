import { ChangeEvent, useMemo, useState } from 'react';

import { useAppContext } from '../context/AppContext';
import styles from './ModelConfigPanel.module.css';

type ConfigKey = 'providerName' | 'modelName' | 'baseUrl' | 'apiKey';

export function ModelConfigPanel() {
  const {
    state: { modelConfig },
    dispatch
  } = useAppContext();
  const [showApiKey, setShowApiKey] = useState(false);

  const maskedHint = useMemo(() => {
    if (!modelConfig.apiKey) {
      return '未填写，当前仅用于前端原型展示';
    }

    return '仅保存在当前会话内存中，刷新页面后不会保留';
  }, [modelConfig.apiKey]);

  const handleChange = (key: ConfigKey) => (event: ChangeEvent<HTMLInputElement>) => {
    dispatch({
      type: 'updateConfig',
      payload: {
        [key]: event.target.value
      }
    });
  };

  return (
    <section className={`panel panelStrong ${styles.panel}`}>
      <div className={styles.header}>
        <div>
          <p className="eyebrow">Model Setup</p>
          <h2 className="section-title">模型配置</h2>
        </div>
        <span className={styles.sessionTag}>Session Only</span>
      </div>

      <p className="section-copy">
        先预留你自己的模型名称、Base URL 与 API Key，当前不会真正请求接口，后续接后端时可直接复用此结构
      </p>

      <div className={styles.fields}>
        <label className="field">
          <span className="fieldLabel">Provider Name</span>
          <input
            className="input"
            type="text"
            value={modelConfig.providerName}
            onChange={handleChange('providerName')}
            placeholder="例如 OpenAI Compatible"
          />
        </label>

        <label className="field">
          <span className="fieldLabel">Model Name</span>
          <input
            className="input"
            type="text"
            value={modelConfig.modelName}
            onChange={handleChange('modelName')}
            placeholder="例如 gpt-4.1-mini"
          />
        </label>

        <label className="field">
          <span className="fieldLabel">Base URL</span>
          <input
            className="input"
            type="text"
            value={modelConfig.baseUrl}
            onChange={handleChange('baseUrl')}
            placeholder="https://api.example.com/v1"
          />
        </label>

        <label className="field">
          <div className={styles.apiLabelRow}>
            <span className="fieldLabel">API Key</span>
            <button
              className={styles.inlineButton}
              type="button"
              onClick={() => setShowApiKey((current) => !current)}
            >
              {showApiKey ? '隐藏' : '显示'}
            </button>
          </div>
          <input
            className="input"
            type={showApiKey ? 'text' : 'password'}
            value={modelConfig.apiKey}
            onChange={handleChange('apiKey')}
            placeholder="sk-..."
          />
        </label>
      </div>

      <div className={styles.footer}>
        <span className="statusText">{maskedHint}</span>
        <span className={styles.todoChip}>TODO(api): 后续从服务层读取</span>
      </div>
    </section>
  );
}
