import { Link } from 'react-router-dom';

import { ModelConfigPanel } from '../components/ModelConfigPanel';
import { useAppContext } from '../context/AppContext';
import styles from './HomePage.module.css';

const SYSTEM_HIGHLIGHTS = ['完整三阶段模拟', '实时攻防推进', '赛后自动复盘'];

const SYSTEM_FEATURES = [
  {
    step: '01',
    title: '沉浸式训练流程',
    description: '从开篇陈词到自由辩论，再到总结陈词，整场训练按真实辩论节奏推进。'
  },
  {
    step: '02',
    title: '即时观察攻防变化',
    description: '你可以边训练边感受节奏转换、回应质量和核心争点是否被自己稳稳拿住。'
  },
  {
    step: '03',
    title: '训练后直接查看报告',
    description: '系统会在结束后整理重点交锋、关键转折和提升建议，方便你马上复盘。'
  }
];

const TRAINING_STEPS = [
  {
    step: '01',
    title: '填写模型信息',
    description: '先完成模型名称、接口地址和访问密钥配置。'
  },
  {
    step: '02',
    title: '进入全真模拟',
    description: '设定辩题与持方后开始训练，系统会按阶段推进整场对练。'
  },
  {
    step: '03',
    title: '查看赛后复盘',
    description: '训练结束后直接查看分析报告，并按需导出 PDF 继续复盘。'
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
