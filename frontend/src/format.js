export const rupees = (amount) => `₹${amount.toLocaleString('en-IN')}`

export const price = ({ rupees_per_month: amount, is_upper_bound: isUpperBound }) =>
  (isUpperBound ? 'up to ' : '') + rupees(amount)

export const when = (time) =>
  new Date(time).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
