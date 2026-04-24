import { ChangeEvent, useMemo, useState } from 'react';

import { useAppContext } from '../context/AppContext';
import styles from './ModelConfigPanel.module.css';

type ConfigKey = 'modelName' | 'baseUrl' | 'apiKey';

interface ModelConfigPanelProps {
  embedded?: boolean;
  inlineFields?: boolean;
}

export function ModelConfigPanel({ embedded = false, inlineFields = false }: ModelConfigPanelProps) {
  const {
    state: { modelConfig },
    dispatch
  } = useAppContext();
  const [showApiKey, setShowApiKey] = useState(false);

  const configReady = useMemo(
    () => Boolean(modelConfig.modelName.trim() && modelConfig.baseUrl.trim() && modelConfig.apiKey.trim()),
    [modelConfig.apiKey, modelConfig.baseUrl, modelConfig.modelName]
  );

  const statusHint = configReady
    ? '三项配置已准备好，你可以直接进入训练'
    : '需要先完成模型名称、接口地址和访问密钥，才能开始模拟';

  const handleChange = (key: ConfigKey) => (event: ChangeEvent<HTMLInputElement>) => {
    dispatch({
      type: 'updateConfig',
      payload: {
        [key]: event.target.value
      }
    });
  };

  const panelClassName = embedded
    ? `${styles.panel} ${styles.panelEmbedded}`
    : `panel panelStrong ${styles.panel}`;
  const fieldsClassName = inlineFields
    ? `${styles.fields} ${styles.fieldsInline}`
    : styles.fields;

  return (
    <section className={panelClassName}>
      <div className={styles.header}>
        <div>
          <p className="eyebrow">模型接入</p>
          <h2 className="section-title">模型配置</h2>
        </div>
        <span className={styles.sessionTag}>当前会话生效</span>
      </div>


      <div className={fieldsClassName}>
        <label className={`field ${styles.fieldItem}`}>
          <span className="fieldLabel">模型名称</span>
          <input
            className="input"
            type="text"
            value={modelConfig.modelName}
            onChange={handleChange('modelName')}
            placeholder="例如：gpt-4o-mini"
          />
        </label>

        <label className={`field ${styles.fieldItem}`}>
          <span className="fieldLabel">接口地址</span>
          <input
            className="input"
            type="text"
            value={modelConfig.baseUrl}
            onChange={handleChange('baseUrl')}
            placeholder="例如：https://api.example.com/v1"
          />
        </label>

        <label className={`field ${styles.fieldItem}`}>
          <div className={styles.apiLabelRow}>
            <span className="fieldLabel">访问密钥</span>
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
            placeholder="请输入访问密钥"
          />
        </label>
      </div>

      <div className={styles.footer}>
        <span className="statusText">{statusHint}</span>
      </div>
    </section>
  );
}
