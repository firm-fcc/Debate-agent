import { StageOption } from '../types';
import styles from './StageSelector.module.css';

interface StageSelectorProps {
  options: StageOption[];
  currentStage: string;
  onStageChange: (stage: StageOption['id']) => void;
}

export function StageSelector({ options, currentStage, onStageChange }: StageSelectorProps) {
  return (
    <section className={styles.selector}>
      {options.map((option, index) => {
        const isActive = currentStage === option.id;

        return (
          <button
            key={option.id}
            className={`${styles.stageCard} ${isActive ? styles.stageCardActive : ''}`}
            type="button"
            onClick={() => onStageChange(option.id)}
          >
            <span className={styles.order}>0{index + 1}</span>
            <div className={styles.content}>
              <strong>{option.title}</strong>
              <span>{option.subtitle}</span>
            </div>
          </button>
        );
      })}
    </section>
  );
}
