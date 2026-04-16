import { StageOption } from '../types';
import styles from './DigitalAvatarPanel.module.css';

interface DigitalAvatarPanelProps {
  stage: StageOption;
  status: 'idle' | 'thinking' | 'speaking';
  modelName: string;
}

const statusCopy = {
  idle: '待命中',
  thinking: '正在组织反击点',
  speaking: '已生成回应'
};

export function DigitalAvatarPanel({ stage, status, modelName }: DigitalAvatarPanelProps) {
  return (
    <section className={`panel panelStrong ${styles.panel}`}>
      <div className={styles.header}>
        <div>
          <p className="eyebrow">Avatar Deck</p>
          <h2 className="section-title">数字人展示区</h2>
        </div>
        <span className={`${styles.status} ${styles[`status${status[0].toUpperCase()}${status.slice(1)}`]}`}>
          {statusCopy[status]}
        </span>
      </div>

      <div className={styles.avatarStage}>
        <span className="tag">{stage.title}</span>
        <p>{stage.cue}</p>
      </div>

      <div className={styles.avatarArena}>
        <div className={styles.orbit} />
        <div className={styles.orbitInner} />
        <div className={styles.avatarCore}>
          <div className={styles.avatarFace} />
        </div>
      </div>

      <div className={styles.metaGrid}>
        <div className={styles.metaCard}>
          <span>数字人驱动</span>
          <strong>前端占位动画</strong>
        </div>
        <div className={styles.metaCard}>
          <span>模拟引擎</span>
          <strong>{modelName || 'Mock Engine'}</strong>
        </div>
      </div>

      <div className={styles.todoList}>
        <div>TODO(api): 接入数字人/TTS</div>
        <div>TODO(api): 接入视频流或口型驱动</div>
      </div>
    </section>
  );
}
