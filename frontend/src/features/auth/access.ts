export const roleLabels = { super_admin: 'Super Admin', org_admin: 'Organization Admin', manager: 'Procurement Manager', employee: 'Employee', approver: 'Approver' }
export const buyer = (role: string) => role === 'org_admin' || role === 'manager'
export const reviewer = (role: string) => role === 'org_admin' || role === 'approver'
