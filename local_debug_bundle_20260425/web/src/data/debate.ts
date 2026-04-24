import { StageOption } from '../types';

export const STAGE_OPTIONS: StageOption[] = [
  {
    id: 'opening',
    title: '开篇陈词',
    subtitle: '立论建立',
    prompt: '给出核心定义、价值框架与主张',
    cue: '聚焦界定问题、立场和第一性原则'
  },
  {
    id: 'freeDebate',
    title: '自由辩论',
    subtitle: '追问拆解',
    prompt: '围绕对方漏洞展开追击与回收论点',
    cue: '优先拆前提、逼问证据、夺回叙事节奏'
  },
  {
    id: 'closing',
    title: '总结陈词',
    subtitle: '框架收束',
    prompt: '提炼胜负关键并完成最后定调',
    cue: '回扣裁判视角，总结优劣并压实结论'
  }
];
