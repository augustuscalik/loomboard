// Status names and colours in one place: green done/complete, yellow waiting, blue in progress, red to buy, grey not started.
import { t } from './i18n.js';
export const PS = { buy: t('To buy'), ordered: t('Ordered'), have: t('In stock'), fitted: t('Fitted') };
export const TS = { todo: t('To do'), doing: t('In progress##task'), waiting: t('Waiting'), done: t('Done') };
export const PR = { '': t('Normal##priority'), high: t('High##priority'), low: t('Low##priority') }; // task priority
export const DS = { plan: t('Planning'), active: t('In progress##project'), waiting: t('Waiting'), done: t('Done') }; // project and sub-project
const TONE = { buy: 'kirmizi', ordered: 'sari', have: 'yesil', fitted: 'mavi', todo: 'gri', doing: 'mavi', waiting: 'sari', done: 'yesil', plan: 'gri', active: 'mavi' };
export const tone = s => TONE[s] || 'gri';
