import styles from './TranscriptPanel.module.css';

interface TranscriptPanelProps {
  title: string;
  prompt: string;
  cue: string;
  liveTranscript: string;
  lastSubmittedText: string;
  isListening: boolean;
}

export function TranscriptPanel({
  title,
  prompt,
  cue,
  liveTranscript,
  lastSubmittedText,
  isListening
}: TranscriptPanelProps) {
  return (
    <section className={`panel ${styles.panel}`}>
      <div className={styles.header}>
        <div>
          <p className="eyebrow">Live Mirror</p>
          <h2 className="section-title">{title}</h2>
        </div>
        <span className={`${styles.status} ${isListening ? styles.statusActive : ''}`}>
          {isListening ? '语音采集中' : '等待输入'}
        </span>
      </div>

      <p className="section-copy">{prompt}</p>

      <div className={styles.transcriptBox}>
        <span className={styles.caption}>实时文字镜像</span>
        <p className={styles.transcriptText}>
          {liveTranscript || '点击麦克风后，识别中的文本会实时显示在这里'}
        </p>
      </div>

      <div className={styles.submittedBox}>
        <span className={styles.caption}>最近一次提交</span>
        <p className={styles.submittedText}>{lastSubmittedText || '尚未提交发言'}</p>
      </div>

      <div className={styles.cue}>
        <span className={styles.caption}>战术提示</span>
        <p>{cue}</p>
      </div>
    </section>
  );
}
