package interview.guide.modules.user.service;

import interview.guide.common.exception.BusinessException;
import interview.guide.common.exception.ErrorCode;
import interview.guide.modules.user.model.CurrentUserResponse;
import interview.guide.modules.user.model.RegisterRequest;
import interview.guide.modules.user.model.UserEntity;
import interview.guide.modules.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Locale;

@Service
@RequiredArgsConstructor
public class AuthService {

  private final UserRepository userRepository;
  private final PasswordEncoder passwordEncoder;

  @Transactional
  public CurrentUserResponse register(RegisterRequest request) {
    String username = request.username().trim();
    String email = request.email().trim().toLowerCase(Locale.ROOT);
    if (userRepository.existsByUsernameIgnoreCase(username)) {
      throw new BusinessException(ErrorCode.USERNAME_ALREADY_EXISTS);
    }
    if (userRepository.existsByEmailIgnoreCase(email)) {
      throw new BusinessException(ErrorCode.EMAIL_ALREADY_EXISTS);
    }
    UserEntity user = UserEntity.builder()
      .username(username)
      .email(email)
      .passwordHash(passwordEncoder.encode(request.password()))
      .build();
    try {
      return CurrentUserResponse.from(userRepository.save(user));
    } catch (DataIntegrityViolationException e) {
      throw new BusinessException(ErrorCode.BAD_REQUEST, "用户名或邮箱已被注册", e);
    }
  }
}
