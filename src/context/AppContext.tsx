import {
  Dispatch,
  PropsWithChildren,
  createContext,
  useContext,
  useMemo,
  useReducer
} from 'react';

import { AppMode, DebateMessage, DebateStage, ModelConfig } from '../types';

interface AppState {
  activeMode: AppMode;
  modelConfig: ModelConfig;
  simulation: {
    currentStage: DebateStage;
    messages: DebateMessage[];
  };
}

type AppAction =
  | { type: 'setMode'; payload: AppMode }
  | { type: 'updateConfig'; payload: Partial<ModelConfig> }
  | { type: 'setStage'; payload: DebateStage }
  | { type: 'appendMessage'; payload: DebateMessage };

interface AppContextValue {
  state: AppState;
  dispatch: Dispatch<AppAction>;
}

const initialState: AppState = {
  activeMode: 'simulation',
  modelConfig: {
    providerName: 'OpenAI Compatible',
    modelName: 'gpt-4.1-mini',
    apiKey: '',
    baseUrl: 'https://api.example.com/v1'
  },
  simulation: {
    currentStage: 'opening',
    messages: []
  }
};

function appReducer(state: AppState, action: AppAction): AppState {
  switch (action.type) {
    case 'setMode':
      return {
        ...state,
        activeMode: action.payload
      };
    case 'updateConfig':
      return {
        ...state,
        modelConfig: {
          ...state.modelConfig,
          ...action.payload
        }
      };
    case 'setStage':
      return {
        ...state,
        simulation: {
          ...state.simulation,
          currentStage: action.payload
        }
      };
    case 'appendMessage':
      return {
        ...state,
        simulation: {
          ...state.simulation,
          messages: [...state.simulation.messages, action.payload]
        }
      };
    default:
      return state;
  }
}

const AppContext = createContext<AppContextValue | undefined>(undefined);

export function AppProvider({ children }: PropsWithChildren) {
  const [state, dispatch] = useReducer(appReducer, initialState);

  const value = useMemo(
    () => ({
      state,
      dispatch
    }),
    [state]
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useAppContext() {
  const context = useContext(AppContext);

  if (!context) {
    throw new Error('useAppContext must be used within AppProvider');
  }

  return context;
}
