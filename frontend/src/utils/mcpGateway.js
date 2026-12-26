// 配置模板不含真实令牌。只有刚签发的令牌可由用户显式复制到完整配置中。
import api from '../api.js'

export function mcpConfig(endpoint, token = '<YOUR_MCP_TOKEN>') {
  return JSON.stringify({
    mcpServers: {
      uniemployee: { type: 'http', url: endpoint, headers: { Authorization: `Bearer ${token}` } },
    },
  }, null, 2)
}

export async function downloadSkill(employeeId) {
  const { data, headers } = await api.get(
    `/mcp-gateway/employees/${encodeURIComponent(employeeId)}/skill`, { responseType: 'blob' },
  )
  const filename = headers['content-disposition']?.match(/filename="([a-z0-9-]+\.zip)"/)?.[1]
  if (!filename || !data.size) throw new Error('下载包无效')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(data)
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10000)
}
