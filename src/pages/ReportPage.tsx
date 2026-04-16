import { FormEvent, useEffect, useMemo, useState } from 'react';

import { AnalysisCards } from '../components/AnalysisCards';
import { useAppContext } from '../context/AppContext';
import { generateReportAnalysis } from '../services/reportService';
import { ReportAnalysis } from '../types';
import { downloadMarkdownFile } from '../utils/download';
import styles from './ReportPage.module.css';

export function ReportPage() {
  const {
    state: { modelConfig },
    dispatch
  } = useAppContext();
  const [topic, setTopic] = useState('公共政策辩题');
  const [transcript, setTranscript] = useState('');
  const [analysis, setAnalysis] = useState<ReportAnalysis | null>(null);
  const [error, setError] = useState('');
  const [isGenerating, setIsGenerating] = useState(false);

  const transcriptStats = useMemo(() => {
    const trimmed = transcript.trim();
    const characters = trimmed.length;
    const paragraphs = trimmed ? trimmed.split(/\n+/).filter(Boolean).length : 0;

    return {
      characters,
      paragraphs
    };
  }, [transcript]);

  useEffect(() => {
    dispatch({ type: 'setMode', payload: 'report' });
  }, [dispatch]);

  const handleGenerate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (!transcript.trim()) {
      setError('请先输入整场辩论文本');
      return;
    }

    setError('');
    setIsGenerating(true);

    try {
      const nextAnalysis = await generateReportAnalysis(topic.trim(), transcript.trim(), modelConfig);
      setAnalysis(nextAnalysis);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : '生成报告失败，请稍后再试');
    } finally {
      setIsGenerating(false);
    }
  };

  return (
    <div className="page">
      <section className="page-hero">
        <p className="eyebrow">Report Mode</p>
        <h1 className="page-title">把整场辩论压缩成一份可复用的战术分析报告</h1>
        <p className="page-description">
          先粘贴完整文本，再让服务层统一输出亮点、漏洞与下一轮建议，当前结果由 mock 分析服务生成，后续可以直接替换为真实模型接口
        </p>
      </section>

      <section className={styles.layout}>
        <form className={`panel panelStrong ${styles.inputPanel}`} onSubmit={handleGenerate}>
          <div className={styles.panelHeader}>
            <div>
              <h2 className="section-title">整场文本输入</h2>
              <p className="section-copy">可附带辩题名称，帮助后续分析报告更清晰地归档</p>
            </div>
            <span className="tag">{modelConfig.modelName || 'Mock Engine'}</span>
          </div>

          <label className="field">
            <span className="fieldLabel">辩题 / 标题</span>
            <input
              className="input"
              type="text"
              value={topic}
              onChange={(event) => setTopic(event.target.value)}
              placeholder="例如 人工智能是否应更严格监管"
            />
          </label>

          <label className="field">
            <span className="fieldLabel">整场辩论文本</span>
            <textarea
              className={`textarea ${styles.transcriptInput}`}
              value={transcript}
              onChange={(event) => setTranscript(event.target.value)}
              placeholder="将整场辩论发言按顺序粘贴到这里"
            />
          </label>

          <div className={styles.metaBar}>
            <span className="statusText">{transcriptStats.characters} 字符</span>
            <span className="statusText">{transcriptStats.paragraphs} 段落</span>
            <span className="statusText">TODO(api): 后续可上传 txt / docx</span>
          </div>

          <div className={styles.actionRow}>
            <button className="buttonPrimary" type="submit" disabled={isGenerating}>
              {isGenerating ? '分析生成中...' : '生成战术分析'}
            </button>
            <button
              className="buttonGhost"
              type="button"
              onClick={() => {
                setTranscript('');
                setAnalysis(null);
                setError('');
              }}
            >
              清空文本
            </button>
          </div>

          {error && <p className="errorText">{error}</p>}
        </form>

        <section className={styles.outputColumn}>
          {analysis ? (
            <>
              <AnalysisCards analysis={analysis} />

              <section className={`panel ${styles.markdownPanel}`}>
                <div className={styles.markdownHeader}>
                  <div>
                    <span className={styles.markdownLabel}>Raw Markdown</span>
                    <h2 className="section-title">原始报告内容</h2>
                  </div>
                  <button
                    className="buttonSecondary"
                    type="button"
                    onClick={() => {
                      const safeTopic = (topic || 'battle-report').replace(/[\\/:*?"<>|]/g, '-');
                      downloadMarkdownFile(`${safeTopic}.md`, analysis.markdown);
                    }}
                  >
                    下载 Markdown
                  </button>
                </div>

                <pre className={styles.markdownBlock}>{analysis.markdown}</pre>
              </section>
            </>
          ) : (
            <section className={`panel ${styles.emptyState}`}>
              <span className={styles.markdownLabel}>Awaiting Input</span>
              <h2 className="section-title">分析结果将在这里生成</h2>
              <p className="section-copy">
                输出区域会同时展示可阅读的卡片视图与原始 Markdown，下载按钮会在生成结果后可用
              </p>
            </section>
          )}
        </section>
      </section>
    </div>
  );
}
