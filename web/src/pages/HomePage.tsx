import { ModeCard } from '../components/ModeCard';
import { ModelConfigPanel } from '../components/ModelConfigPanel';
import { useAppContext } from '../context/AppContext';
import styles from './HomePage.module.css';

export function HomePage() {
  const { dispatch } = useAppContext();

  return (
    <div className="page">
      <section className={`panel panelStrong ${styles.hero}`}>
        <div className={styles.heroCopy}>
          <p className="eyebrow">Debate Agent Prototype</p>
          <h1 className="page-title">把辩论训练做成一套可切换的策略工作台</h1>
        </div>

        <div className={styles.heroStats}>
          <div className={styles.statCard}>
            <span>Mode A</span>
            <strong>全真模拟</strong>
            <p>按辩论阶段切换节奏，用文本和语音与模拟辩手交锋</p>
          </div>
          <div className={styles.statCard}>
            <span>After Match</span>
            <strong>赛后分析报告</strong>
            <p>整场模拟结束后自动生成分析报告，并支持同页查看与 PDF 下载</p>
          </div>
        </div>
      </section>

      <section className={styles.grid}>
        <div className={styles.modeGrid}>
          <ModeCard
            accent="orange"
            eyebrow="Simulation"
            title="全真模拟模式"
            description="模拟真实赛场中的阶段切换和即时回应，辩论结束后会自动生成赛后分析报告"
            features={['阶段高亮切换', '语音/文字双输入', '赛后报告自动生成与 PDF 下载']}
            to="/simulation"
            actionText="进入模拟"
            onSelect={() => {
              dispatch({ type: 'setMode', payload: 'simulation' });
            }}
          />
        </div>

        <ModelConfigPanel />
      </section>

      <section className={`panel ${styles.notice}`}>
        <div>
          <h2 className="section-title">当前原型说明</h2>
          <p className="section-copy">
            后端接口暂未接入，数字人展示与赛后分析结果均由前端 mock 服务返回，相关接入点已集中标注在服务层，后续可替换为真实 API
          </p>
        </div>
        <div className={styles.noticeTags}>
          <span className="tag">TODO(api): 大模型对话</span>
          <span className="tag">TODO(api): 数字人 / TTS</span>
          <span className="tag">TODO(api): 报告生成与 PDF</span>
        </div>
      </section>
    </div>
  );
}
