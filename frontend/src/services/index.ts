import type { AdminService } from './adminService'
import type { AuthService } from './authService'
import type { ProfileService } from './profileService'
import type { QueryService } from './queryService'
import { mockAdminService } from './mock/mockAdminService'
import { mockAuthService } from './mock/mockAuthService'
import { mockProfileService } from './mock/mockProfileService'
import { mockQueryService } from './mock/mockQueryService'
import { realAdminService } from './real/realAdminService'
import { realAuthService } from './real/realAuthService'
import { realProfileService } from './real/realProfileService'
import { realQueryService } from './real/realQueryService'

const useMock = import.meta.env.VITE_USE_MOCK === 'true'

export const authService: AuthService = useMock ? mockAuthService : realAuthService
export const queryService: QueryService = useMock ? mockQueryService : realQueryService
export const profileService: ProfileService = useMock ? mockProfileService : realProfileService
export const adminService: AdminService = useMock ? mockAdminService : realAdminService
