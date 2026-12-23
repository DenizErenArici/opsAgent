import { useQuery } from '@tanstack/react-query'
import { api, setCsrf } from './api'
import { ROLE_RANK, type Me, type Role } from './types'

// Oturum: kim, hangi şirket, rol, CSRF değeri. Rol her istekte sunucuda yeniden kontrol edilir;
// buradaki kontrol sadece düğmeleri gizlemek içindir (güvenlik değil, kolaylık).
export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      const me = await api.get<Me>('/me')
      setCsrf(me.csrf_token)
      return me
    },
    staleTime: 60_000,
  })
}

export function can(me: Me | undefined, role: Role): boolean {
  return !!me && ROLE_RANK[me.role] >= ROLE_RANK[role]
}
