package interview.guide.modules.user.service;

import interview.guide.common.exception.BusinessException;
import interview.guide.common.exception.ErrorCode;
import interview.guide.common.security.PlatformUserPrincipal;
import interview.guide.modules.user.model.UserEntity;
import interview.guide.modules.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;

import java.util.Optional;

@Service
@RequiredArgsConstructor
public class CurrentUserService {

  private final UserRepository userRepository;

  public Long requireUserId() {
    return requirePrincipal().userId();
  }

  public Optional<Long> getUserId() {
    Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
    if (authentication != null
      && authentication.isAuthenticated()
      && authentication.getPrincipal() instanceof PlatformUserPrincipal principal) {
      return Optional.of(principal.userId());
    }
    return Optional.empty();
  }

  public UserEntity requireUser() {
    Long userId = requireUserId();
    return userRepository.findById(userId)
      .orElseThrow(() -> new BusinessException(ErrorCode.UNAUTHORIZED, "登录用户不存在"));
  }

  private PlatformUserPrincipal requirePrincipal() {
    Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
    if (authentication == null
      || !authentication.isAuthenticated()
      || !(authentication.getPrincipal() instanceof PlatformUserPrincipal principal)) {
      throw new BusinessException(ErrorCode.UNAUTHORIZED, "请先登录");
    }
    return principal;
  }
}
