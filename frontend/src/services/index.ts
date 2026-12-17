import type { AdminService } from './adminService'
import type { AuthService } from './authService'
import type { ProfileService } from './profileService'
import type { QueryService } from './queryService'
import { mockAdminService } from './mock/mockAdminService'
import { mockAuthService } from './mock/mockAuthService'
import { mockProfileService } from './mock/mockProfileService'
import { mockQueryService } from './mock/mockQueryService'

// Single swap point: replace with FastAPI-backed clients in the backend phase.
export const authService: AuthService = mockAuthService
export const queryService: QueryService = mockQueryService
export const profileService: ProfileService = mockProfileService
export const adminService: AdminService = mockAdminService
