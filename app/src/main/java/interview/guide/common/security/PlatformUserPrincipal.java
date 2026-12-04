package interview.guide.common.security;

import interview.guide.modules.user.model.UserEntity;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

import java.io.Serial;
import java.util.Collection;
import java.util.List;

public record PlatformUserPrincipal(
  Long userId,
  String username,
  String password,
  String status,
  String role
) implements UserDetails {

  @Serial
  private static final long serialVersionUID = 1L;

  public static PlatformUserPrincipal from(UserEntity user) {
    return new PlatformUserPrincipal(
      user.getId(),
      user.getUsername(),
      user.getPasswordHash(),
      user.getStatus(),
      user.getRole()
    );
  }

  @Override
  public Collection<? extends GrantedAuthority> getAuthorities() {
    return List.of(new SimpleGrantedAuthority("ROLE_" + role));
  }

  @Override
  public String getUsername() {
    return username;
  }

  @Override
  public String getPassword() {
    return password;
  }

  @Override
  public boolean isEnabled() {
    return "ACTIVE".equals(status);
  }
}
