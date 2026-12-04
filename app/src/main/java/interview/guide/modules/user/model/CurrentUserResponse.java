package interview.guide.modules.user.model;

public record CurrentUserResponse(
  Long id,
  String username,
  String email,
  String avatarUrl
) {
  public static CurrentUserResponse from(UserEntity user) {
    return new CurrentUserResponse(
      user.getId(), user.getUsername(), user.getEmail(), user.getAvatarUrl()
    );
  }
}
