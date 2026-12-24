/**
 * pdf/styles.ts — Editorial institutional palette & StyleSheet for the
 * 12-page A4 OpenPlanet City Climate Risk Dossier.
 *
 * Cover: dark navy (#0B1220) full-bleed with teal/crimson accents.
 * Interior pages: crisp white (#FFFFFF), high-contrast slate typography
 * (#0F172A navy, #334155 body, #64748B muted), crimson (#E11D48) for risk,
 * teal (#0D9488) for adaptation/savings.
 */

import { StyleSheet } from '@react-pdf/renderer';

export const COVER_BG = '#0B1220';
export const COVER_CARD = '#111B2E';
export const COVER_BORDER = '#1E2D4A';
export const NAVY = '#0F172A';
export const INK = '#1E293B';
export const BODY = '#334155';
export const MUTED = '#64748B';
export const RULE = '#E2E8F0';
export const RULE_DARK = '#CBD5E1';
export const FILL = '#F8FAFC';
export const FILL_ALT = '#F1F5F9';
export const CRIMSON = '#E11D48';
export const CRIMSON_SOFT = '#FFF1F2';
export const CRIMSON_BORDER = '#FECDD3';
export const AMBER = '#D97706';
export const AMBER_SOFT = '#FFFBEB';
export const AMBER_BORDER = '#FDE68A';
export const TEAL = '#0D9488';
export const TEAL_SOFT = '#F0FDFA';
export const TEAL_BORDER = '#99F6E4';
export const SKY = '#0284C7';
export const SKY_SOFT = '#F0F9FF';
export const SKY_BORDER = '#BAE6FD';
export const HEAT = ['#2DD4BF', '#FACC15', '#FB7185', '#E11D48'] as const;

export const PAGE_W = 595.28;
export const PAGE_H = 841.89;
export const PAD_X = 36;
export const CONTENT_W = PAGE_W - PAD_X * 2; // 523.28 pt

export const s = StyleSheet.create({
  // ── Cover Page (dark full-bleed) ──
  coverPage: {
    backgroundColor: COVER_BG,
    color: '#F8FAFC',
    fontFamily: 'Helvetica',
    padding: 0,
    position: 'relative',
  },
  coverInner: {
    paddingTop: 34,
    paddingBottom: 32,
    paddingHorizontal: 38,
    flex: 1,
    justifyContent: 'space-between',
  },
  coverTopRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    borderBottomWidth: 0.75,
    borderBottomColor: COVER_BORDER,
    paddingBottom: 12,
  },
  coverBrand: {
    fontFamily: 'Helvetica-Bold',
    fontSize: 9,
    letterSpacing: 1.8,
    color: '#F8FAFC',
    textTransform: 'uppercase',
  },
  coverBrandSub: {
    fontSize: 7,
    letterSpacing: 1.2,
    color: '#94A3B8',
    textTransform: 'uppercase',
    marginTop: 2,
  },
  coverBadgeRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 5,
    marginTop: 14,
  },
  coverPill: {
    fontSize: 7.2,
    fontFamily: 'Helvetica-Bold',
    letterSpacing: 0.6,
    textTransform: 'uppercase',
    paddingVertical: 3,
    paddingHorizontal: 7,
    borderRadius: 3,
    borderWidth: 0.6,
  },
  coverTitle: {
    fontFamily: 'Times-Bold',
    fontSize: 34,
    color: '#FFFFFF',
    lineHeight: 1.08,
    marginTop: 8,
  },
  coverCountry: {
    fontSize: 13,
    color: '#CBD5E1',
    marginTop: 4,
  },
  coverMetaGrid: {
    flexDirection: 'row',
    borderTopWidth: 0.75,
    borderTopColor: COVER_BORDER,
    paddingTop: 10,
    gap: 12,
  },
  coverMetaItem: {
    flex: 1,
  },
  coverMetaLabel: {
    fontSize: 6.5,
    color: '#64748B',
    textTransform: 'uppercase',
    letterSpacing: 0.8,
    fontFamily: 'Helvetica-Bold',
  },
  coverMetaValue: {
    fontSize: 8.2,
    color: '#E2E8F0',
    marginTop: 2,
    fontFamily: 'Courier',
  },

  // ── Interior Pages (crisp white A4) ──
  page: {
    backgroundColor: '#FFFFFF',
    paddingTop: 46,
    paddingBottom: 42,
    paddingHorizontal: PAD_X,
    fontFamily: 'Helvetica',
    fontSize: 8.6,
    color: INK,
    lineHeight: 1.38,
  },
  runHeader: {
    position: 'absolute',
    top: 18,
    left: PAD_X,
    right: PAD_X,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    fontSize: 6.8,
    fontFamily: 'Helvetica',
    color: MUTED,
    borderBottomWidth: 0.6,
    borderBottomColor: RULE,
    paddingBottom: 5,
  },
  runFooter: {
    position: 'absolute',
    bottom: 18,
    left: PAD_X,
    right: PAD_X,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    fontSize: 6.6,
    fontFamily: 'Helvetica',
    color: MUTED,
    borderTopWidth: 0.6,
    borderTopColor: RULE,
    paddingTop: 5,
  },
  eyebrow: {
    fontFamily: 'Helvetica-Bold',
    fontSize: 7,
    color: TEAL,
    textTransform: 'uppercase',
    letterSpacing: 1.4,
    marginBottom: 3,
  },
  pageTitle: {
    fontFamily: 'Times-Bold',
    fontSize: 18,
    color: NAVY,
    lineHeight: 1.15,
  },
  pageLead: {
    fontSize: 8.4,
    color: MUTED,
    marginTop: 3,
    lineHeight: 1.36,
  },
  hr: { borderBottomWidth: 1, borderBottomColor: NAVY, marginTop: 7, marginBottom: 10 },
  hrThin: { borderBottomWidth: 0.6, borderBottomColor: RULE, marginVertical: 7 },
  sectionH: {
    fontFamily: 'Helvetica-Bold',
    fontSize: 9.2,
    color: NAVY,
    textTransform: 'uppercase',
    letterSpacing: 0.6,
    marginTop: 10,
    marginBottom: 4,
  },
  subH: {
    fontFamily: 'Helvetica-Bold',
    fontSize: 8.2,
    color: INK,
    marginTop: 7,
    marginBottom: 3,
  },
  p: { fontSize: 8.1, color: BODY, lineHeight: 1.4, marginBottom: 4 },
  small: { fontSize: 7.2, color: MUTED, lineHeight: 1.32 },
  caption: { fontSize: 6.8, color: MUTED, marginTop: 3, lineHeight: 1.28 },
  mono: { fontFamily: 'Courier', fontSize: 7.4, color: NAVY },

  // ── Callout / Banner ──
  callout: {
    borderLeftWidth: 2.5,
    borderLeftColor: NAVY,
    backgroundColor: FILL,
    paddingVertical: 7,
    paddingHorizontal: 9,
    marginVertical: 5,
    borderRadius: 2,
  },
  eqBox: {
    backgroundColor: '#F8FAFC',
    borderWidth: 0.6,
    borderColor: RULE_DARK,
    borderLeftWidth: 2,
    borderLeftColor: SKY,
    paddingVertical: 4,
    paddingHorizontal: 7,
    marginVertical: 3,
    fontFamily: 'Courier',
    fontSize: 6.9,
    color: NAVY,
  },

  // ── KPI Grid ──
  kpiRow: {
    flexDirection: 'row',
    gap: 7,
    marginVertical: 5,
  },
  kpiCard: {
    flex: 1,
    borderWidth: 0.6,
    borderColor: RULE_DARK,
    borderRadius: 3,
    paddingVertical: 7,
    paddingHorizontal: 8,
    backgroundColor: '#FFFFFF',
  },
  kpiLabel: {
    fontSize: 6.5,
    fontFamily: 'Helvetica-Bold',
    color: MUTED,
    textTransform: 'uppercase',
    letterSpacing: 0.5,
  },
  kpiValue: {
    fontSize: 15,
    fontFamily: 'Helvetica-Bold',
    color: NAVY,
    marginTop: 2,
  },
  kpiSub: {
    fontSize: 6.6,
    color: MUTED,
    marginTop: 2,
    lineHeight: 1.25,
  },

  // ── Tables ──
  table: {
    borderWidth: 0.5,
    borderColor: RULE_DARK,
    borderRadius: 2,
    overflow: 'hidden',
    marginVertical: 4,
  },
  tHead: {
    flexDirection: 'row',
    backgroundColor: NAVY,
  },
  th: {
    color: '#FFFFFF',
    fontFamily: 'Helvetica-Bold',
    fontSize: 6.6,
    paddingVertical: 4,
    paddingHorizontal: 5,
    textTransform: 'uppercase',
    letterSpacing: 0.35,
  },
  tRow: {
    flexDirection: 'row',
    borderTopWidth: 0.5,
    borderTopColor: RULE,
    alignItems: 'center',
  },
  tRowAlt: {
    flexDirection: 'row',
    borderTopWidth: 0.5,
    borderTopColor: RULE,
    backgroundColor: FILL,
    alignItems: 'center',
  },
  td: {
    paddingVertical: 3.6,
    paddingHorizontal: 5,
    fontSize: 7.4,
    color: INK,
    lineHeight: 1.28,
  },
  tdMono: {
    paddingVertical: 3.6,
    paddingHorizontal: 5,
    fontSize: 7,
    fontFamily: 'Courier',
    color: NAVY,
  },
  badge: {
    fontSize: 6.2,
    fontFamily: 'Helvetica-Bold',
    textTransform: 'uppercase',
    letterSpacing: 0.35,
    paddingVertical: 1.5,
    paddingHorizontal: 4,
    borderRadius: 2,
  },
  twoCol: {
    flexDirection: 'row',
    gap: 10,
  },
  col: {
    flex: 1,
  },
});
