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
            <span>Mode B</span>
            <strong>战术分析</strong>
            <p>输入整场文本，快速沉淀亮点、漏洞和下一轮调整建议</p>
          </div>
        </div>
      </section>

      <section className={styles.grid}>
        <div className={styles.modeGrid}>
          <ModeCard
            accent="orange"
            eyebrow="Simulation"
            title="全真模拟模式"
            description="模拟真实赛场中的阶段切换和即时回应，适合开篇、追问与结辩训练"
            features={['阶段高亮切换', '语音/文字双输入', '数字人展示区占位']}
            to="/simulation"
            actionText="进入模拟"
            onSelect={() => {
              dispatch({ type: 'setMode', payload: 'simulation' });
            }}
          />
          <ModeCard
            accent="navy"
            eyebrow="Report"
            title="战术分析模式"
            description="把整场辩论转成结构化分析，快速沉淀打法、漏洞与下一轮修改方向"
            features={['整场文本导入', '结构化战术拆解', 'Markdown 报告下载']}
            to="/report"
            actionText="进入分析"
            onSelect={() => {
              dispatch({ type: 'setMode', payload: 'report' });
            }}
          />
        </div>

        <ModelConfigPanel />
      </section>

      <section className={`panel ${styles.notice}`}>
        <div>
          <h2 className="section-title">当前原型说明</h2>
          <p className="section-copy">
            后端接口暂未接入，数字人展示与战术分析结果均由 mock 服务返回，相关接入点已集中标注在服务层，后续可替换为真实 API
          </p>
        </div>
        <div className={styles.noticeTags}>
          <span className="tag">TODO(api): 大模型对话</span>
          <span className="tag">TODO(api): 数字人 / TTS</span>
          <span className="tag">TODO(api): 报告生成</span>
        </div>
      </section>
    </div>
  );
}
