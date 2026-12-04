package interview.guide.common.security;

import interview.guide.modules.user.model.UserEntity;
import interview.guide.modules.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.userdetails.UserDetails;
import org.springframework.security.core.userdetails.UserDetailsService;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class PlatformUserDetailsService implements UserDetailsService {

  private final UserRepository userRepository;

  @Override
  public UserDetails loadUserByUsername(String account) throws UsernameNotFoundException {
    UserEntity user = userRepository
      .findByUsernameIgnoreCaseOrEmailIgnoreCase(account, account)
      .orElseThrow(() -> new UsernameNotFoundException("用户不存在"));
    return PlatformUserPrincipal.from(user);
  }
}
