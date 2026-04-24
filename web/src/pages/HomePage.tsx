import { Link } from 'react-router-dom';

import { ModelConfigPanel } from '../components/ModelConfigPanel';
import { useAppContext } from '../context/AppContext';
import styles from './HomePage.module.css';

const SYSTEM_HIGHLIGHTS = ['完整三阶段模拟', '实时攻防推进', '赛后自动复盘'];

const SYSTEM_FEATURES = [
  {
    step: '01',
    title: '沉浸式全流程模拟',
    description: '聚焦辩论三大核心环节，打造沉浸式全真辩论环境。'
  },
  {
    step: '02',
    title: '多维辩论能力提升',
    description: '在训练中感受专业辩论节奏，打造辩手风格，提升辩论思维。'
  },
  {
    step: '03',
    title: '定制个人战术报告',
    description: '系统会在训练结束后整理能力建模、核心分歧和提升建议，方便一键获取战术报告。'
  }
];

const TRAINING_STEPS = [
  {
    step: '01',
    title: '填写相关信息',
    description: '完成模型接入信息填写后，只需输入辩题与持方便可进入训练。'
  },
  {
    step: '02',
    title: '全真环境模拟',
    description: '系统严格按照开篇陈词、自由辩论、总结陈词的流程推进，解锁人机交互新体验.'
  },
  {
    step: '03',
    title: '查看战术复盘',
    description: '汇总全局信息一键生成分析报告，并且可以按需导出PDF复盘留档。'
  }
];

export function HomePage() {
  const { dispatch } = useAppContext();

  return (
    <div className={`page ${styles.pageShell}`}>
      <section className={styles.layout}>
        <section className={`panel panelStrong ${styles.systemPanel}`}>
          <div className={styles.systemHeader}>
            <h1 className={styles.systemTitle}>Your Private Debate Coach：专属于你的竞技辩论教练</h1>
          </div>

          <div className={styles.highlightRow}>
            {SYSTEM_HIGHLIGHTS.map((item) => (
              <span key={item} className={styles.highlightPill}>
                {item}
              </span>
            ))}
          </div>

          <div className={styles.contentGrid}>
            <article className={styles.infoCard}>
              <span className={styles.cardEyebrow}>系统介绍</span>
              <div className={styles.stepList}>
                {SYSTEM_FEATURES.map((feature) => (
                  <article key={feature.title} className={styles.stepItem}>
                    <span className={styles.stepIndex}>{feature.step}</span>
                    <div className={styles.stepBody}>
                      <strong>{feature.title}</strong>
                      <p>{feature.description}</p>
                    </div>
                  </article>
                ))}
              </div>
            </article>

            <article className={styles.infoCard}>
              <span className={styles.cardEyebrow}>训练流程</span>
              <div className={styles.stepList}>
                {TRAINING_STEPS.map((item) => (
                  <article key={item.step} className={styles.stepItem}>
                    <span className={styles.stepIndex}>{item.step}</span>
                    <div className={styles.stepBody}>
                      <strong>{item.title}</strong>
                      <p>{item.description}</p>
                    </div>
                  </article>
                ))}
              </div>
            </article>
          </div>

          <div className={styles.configSection}>
            <ModelConfigPanel embedded inlineFields />
          </div>

          <div className={styles.actionRow}>
            <Link
              className="buttonPrimary"
              to="/simulation"
              onClick={() => {
                dispatch({ type: 'setMode', payload: 'simulation' });
              }}
            >
              进入全真模拟
            </Link>
            <span className={styles.actionHint}>完成上方模型配置后，就可以开始一场完整训练了！</span>
          </div>
        </section>
      </section>
    </div>
  );
}
