import { ReportAnalysis } from '../types';
import styles from './AnalysisCards.module.css';

interface AnalysisCardsProps {
  analysis: ReportAnalysis;
}

export function AnalysisCards({ analysis }: AnalysisCardsProps) {
  return (
    <div className={styles.grid}>
      <section className={`panel ${styles.summaryCard}`}>
        <span className={styles.label}>Summary</span>
        <h2 className="section-title">战术总览</h2>
        <p className={styles.summary}>{analysis.summary}</p>
      </section>

      <section className={`panel ${styles.listCard}`}>
        <span className={styles.label}>Strengths</span>
        <h3 className={styles.title}>战术亮点</h3>
        <ul className={styles.list}>
          {analysis.strengths.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>

      <section className={`panel ${styles.listCard}`}>
        <span className={styles.label}>Risks</span>
        <h3 className={styles.title}>主要漏洞</h3>
        <ul className={styles.list}>
          {analysis.weaknesses.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>

      <section className={`panel ${styles.listCard}`}>
        <span className={styles.label}>Tactics</span>
        <h3 className={styles.title}>下一轮建议</h3>
        <ul className={styles.list}>
          {analysis.tactics.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>
    </div>
  );
}
