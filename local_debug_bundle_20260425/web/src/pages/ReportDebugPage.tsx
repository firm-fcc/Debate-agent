import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';

import { DebateReportPanel } from '../components/DebateReportPanel';
import { downloadDebateReportPdf, generateDebugDebateReport } from '../services/reportService';
import { DebateReport, DebateReportStatus, DebateSide } from '../types';

function normalizeSide(value: string | null): DebateSide {
  return value === 'opposition' ? 'opposition' : 'proposition';
}

export function ReportDebugPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const topic = searchParams.get('topic')?.trim() || 'temp/input.json 调试报告';
  const userSide = normalizeSide(searchParams.get('side'));
  const forceRefresh = ['1', 'true', 'yes', 'on'].includes((searchParams.get('refresh') || '').toLowerCase());
  const [report, setReport] = useState<DebateReport | null>(null);
  const [status, setStatus] = useState<DebateReportStatus>('generating');
  const [errorMessage, setErrorMessage] = useState('');
  const [isDownloading, setIsDownloading] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function run() {
      setStatus('generating');
      setErrorMessage('');
      setReport(null);

      const result = await generateDebugDebateReport({
        topic,
        userSide,
        forceRefresh
      });

      if (cancelled) {
        return;
      }

      if (result.ok && result.report) {
        setReport(result.report);
        setStatus('ready');
        return;
      }

      setStatus('failed');
      setErrorMessage(result.error || '调试报告生成失败');
    }

    void run();

    return () => {
      cancelled = true;
    };
  }, [forceRefresh, topic, userSide]);

  async function handleDownload() {
    if (!report) {
      return;
    }

    setIsDownloading(true);
    try {
      await downloadDebateReportPdf(report.reportId);
    } finally {
      setIsDownloading(false);
    }
  }

  return (
    <DebateReportPanel
      report={report}
      status={status}
      topic={topic}
      userSide={userSide}
      errorMessage={errorMessage}
      isDownloading={isDownloading}
      onClose={() => navigate('/')}
      onDownload={handleDownload}
    />
  );
}