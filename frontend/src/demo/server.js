import { ACCOUNT, RUPEES_PER_DOLLAR, SAMPLE } from './sample.js'

const WORK_TAKES = 1500 // milliseconds, so people can see that something is going on

/**
 * Answers like the real server, but from memory: nothing is sent anywhere, and everything is back
 * to the start when the page is loaded again. It has only what the demo pages use.
 */
export default function pretendServer() {
  const findings = SAMPLE.map((item) => ({
    ...item,
    status: 'open',
    connection_id: 'demo',
    aws_account_id: ACCOUNT,
    cleanup: null,
  }))
  const lastNight = new Date()
  lastNight.setHours(2, 4, 0, 0)
  if (lastNight > new Date()) lastNight.setDate(lastNight.getDate() - 1)

  let scan = { status: 'succeeded', queued_at: lastNight, finished_at: lastNight }
  const history = []
  const write = (actor, what, rupees = null, at = new Date()) =>
    history.unshift({ id: history.length + 1, at, actor, what, rupees_per_month: rupees })

  const dayBefore = new Date(lastNight - 8 * 60 * 60 * 1000)
  write('user', `Connected AWS account ${ACCOUNT} with a read-only role`, null, dayBefore)
  write('user', `Switched cleanup on for AWS account ${ACCOUNT}`, null, dayBefore)

  const find = (id) => findings.find((finding) => finding.id === id)
  const name = (finding) => `${finding.resource_name} (${finding.resource_id})`
  const sum = (list) => list.reduce((total, finding) => total + finding.rupees_per_month, 0)

  // The work of the scan worker and the cleanup worker, done when someone looks.
  function catchUp() {
    if (scan.status === 'running' && Date.now() - scan.queued_at > WORK_TAKES) {
      scan = { ...scan, status: 'succeeded', finished_at: new Date() }
    }
    for (const finding of findings) {
      if (finding.cleanup && Date.now() - finding.cleanup.approved_at > WORK_TAKES) {
        finding.cleanup = null
        finding.status = 'cleaned'
        write('system', `${finding.done} ${name(finding)}`, finding.rupees_per_month)
      }
    }
  }

  return {
    async getDashboard() {
      catchUp()
      const having = (status) => findings.filter((finding) => finding.status === status)
      const cleaned = having('cleaned')
      return {
        rupees_per_month: sum(having('open')),
        rupees_per_dollar: RUPEES_PER_DOLLAR,
        savings: cleaned.length
          ? {
              cleanups: cleaned.length,
              rupees_per_month: sum(cleaned),
              rupees_so_far: 0, // they are only seconds old
              is_upper_bound: cleaned.some((finding) => finding.is_upper_bound),
            }
          : null,
        connections: [
          {
            id: 'demo',
            aws_account_id: ACCOUNT,
            status: 'active',
            cleanup_status: 'active',
            cleanup_available: true,
            last_scan: scan,
          },
        ],
        open: having('open').map((finding) => ({ ...finding })),
        dismissed: having('dismissed').map((finding) => ({ ...finding })),
      }
    },
    async scanNow() {
      scan = { status: 'running', queued_at: new Date() }
    },
    async dismissFinding(id) {
      find(id).status = 'dismissed'
    },
    async reopenFinding(id) {
      find(id).status = 'open'
    },
    async prepareCleanup(id) {
      return { ...find(id), is_pretend: true }
    },
    async approveCleanup(id) {
      const finding = find(id)
      finding.cleanup = { status: 'approved', approved_at: Date.now() }
      write('user', `Approved: ${finding.ask} ${name(finding)}`)
    },
    async cancelCleanup() {},
    async getHistory() {
      catchUp()
      return [...history]
    },
  }
}
