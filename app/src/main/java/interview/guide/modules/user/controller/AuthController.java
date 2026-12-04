package interview.guide.modules.user.controller;

import interview.guide.common.exception.BusinessException;
import interview.guide.common.exception.ErrorCode;
import interview.guide.common.result.Result;
import interview.guide.common.security.PlatformUserPrincipal;
import interview.guide.modules.user.model.CurrentUserResponse;
import interview.guide.modules.user.model.LoginRequest;
import interview.guide.modules.user.model.RegisterRequest;
import interview.guide.modules.user.model.UserEntity;
import interview.guide.modules.user.repository.UserRepository;
import interview.guide.modules.user.service.AuthService;
import interview.guide.modules.user.service.CurrentUserService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDateTime;
import java.util.Map;

@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

  private final AuthService authService;
  private final CurrentUserService currentUserService;
  private final UserRepository userRepository;
  private final AuthenticationManager authenticationManager;
  private final SecurityContextRepository securityContextRepository;

  @PostMapping("/register")
  public Result<CurrentUserResponse> register(@Valid @RequestBody RegisterRequest request) {
    return Result.success(authService.register(request));
  }

  @PostMapping("/login")
  public Result<CurrentUserResponse> login(
    @Valid @RequestBody LoginRequest request,
    HttpServletRequest servletRequest,
    HttpServletResponse servletResponse
  ) {
    try {
      Authentication authentication = authenticationManager.authenticate(
        UsernamePasswordAuthenticationToken.unauthenticated(
          request.account().trim(), request.password()
        )
      );
      servletRequest.getSession(true);
      servletRequest.changeSessionId();
      SecurityContext context = SecurityContextHolder.createEmptyContext();
      context.setAuthentication(authentication);
      SecurityContextHolder.setContext(context);
      securityContextRepository.saveContext(context, servletRequest, servletResponse);

      PlatformUserPrincipal principal = (PlatformUserPrincipal) authentication.getPrincipal();
      UserEntity user = userRepository.findById(principal.userId())
        .orElseThrow(() -> new BusinessException(ErrorCode.UNAUTHORIZED));
      user.setLastLoginAt(LocalDateTime.now());
      userRepository.save(user);
      return Result.success(CurrentUserResponse.from(user));
    } catch (BadCredentialsException e) {
      throw new BusinessException(ErrorCode.INVALID_CREDENTIALS);
    }
  }

  @PostMapping("/logout")
  public Result<Void> logout(HttpServletRequest request) {
    SecurityContextHolder.clearContext();
    HttpSession session = request.getSession(false);
    if (session != null) {
      session.invalidate();
    }
    return Result.success();
  }

  @GetMapping("/me")
  public Result<CurrentUserResponse> currentUser() {
    return Result.success(CurrentUserResponse.from(currentUserService.requireUser()));
  }

  @GetMapping("/csrf")
  public Result<Map<String, String>> csrf(CsrfToken csrfToken) {
    return Result.success(Map.of(
      "headerName", csrfToken.getHeaderName(),
      "token", csrfToken.getToken()
    ));
  }
}
