import { DebateMessage } from '../types';
import { STAGE_OPTIONS } from '../data/debate';
import styles from './MessageList.module.css';

interface MessageListProps {
  messages: DebateMessage[];
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat('zh-CN', {
    hour: '2-digit',
    minute: '2-digit'
  }).format(new Date(value));
}

export function MessageList({ messages }: MessageListProps) {
  if (messages.length === 0) {
    return (
      <section className={`panel ${styles.emptyPanel}`}>
        <h2 className="section-title">对话工作区</h2>
        <p className="section-copy">
          这里会累积你的发言和模拟辩手的回应，先输入一句立场，或直接用语音开始第一轮攻防
        </p>
      </section>
    );
  }

  return (
    <section className={`panel ${styles.panel}`}>
      <div className={styles.header}>
        <h2 className="section-title">对话工作区</h2>
        <span className="tag">{messages.length} 条发言</span>
      </div>

      <div className={styles.list}>
        {messages.map((message) => {
          const stage = STAGE_OPTIONS.find((option) => option.id === message.stage);

          return (
            <article
              key={message.id}
              className={`${styles.message} ${
                message.role === 'user' ? styles.messageUser : styles.messageAgent
              }`}
            >
              <div className={styles.meta}>
                <span className={styles.role}>{message.role === 'user' ? '你的发言' : '模拟辩手'}</span>
                <span className={styles.stage}>{stage?.title}</span>
                <span className={styles.time}>{formatTime(message.createdAt)}</span>
              </div>
              <p className={styles.content}>{message.content}</p>
            </article>
          );
        })}
      </div>
    </section>
  );
}
