from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.config import settings

Role = Literal["student", "mentor", "admin"]


def _require_college_email(email: str) -> str:
    """Validates that the email belongs to the configured college domain."""
    domain = settings.COLLEGE_EMAIL_DOMAIN
    if domain and not email.lower().endswith(f"@{domain}"):
        raise ValueError(
            f"Only {domain} email addresses are allowed. "
            f"Please use your college email to register."
        )
    return email.lower()


class UserCreate(BaseModel):
    name: str = Field(min_length=2)
    email: EmailStr
    password: str = Field(min_length=8)
    role: Literal["student", "mentor"] = "student"

    @field_validator("email")
    @classmethod
    def college_email_only(cls, v: str) -> str:
        return _require_college_email(v)


class AlumniRegisterRequest(BaseModel):
    """
    Alumni or student mentor application.

    Rules:
    - year = None  → graduated alumni  → domain, title, company REQUIRED
    - year = 2–4   → peer mentor       → all professional fields optional
    - linkedin_url is optional for everyone
    """
    name: str = Field(min_length=2)
    email: EmailStr
    password: str = Field(min_length=8)
    title: Optional[str] = Field(default=None, max_length=200)
    company: Optional[str] = Field(default=None, max_length=200)
    domain: Optional[str] = Field(default=None, max_length=100)
    linkedin_url: Optional[str] = Field(default=None, max_length=300)
    year: Optional[int] = Field(default=None, ge=1, le=4)

    @field_validator("email")
    @classmethod
    def college_email_only(cls, v: str) -> str:
        # Alumni who are graduated professionals can use any email.
        # Only peer mentors (students) need the college email.
        # We enforce the college email conditionally in model_post_init
        # based on whether year is set.
        return v.lower()

    @field_validator("year")
    @classmethod
    def minimum_year(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and v < 2:
            raise ValueError(
                "You must be in 2nd year or above to apply as a peer mentor. "
                "1st year students are not eligible."
            )
        return v

    def model_post_init(self, __context: object) -> None:
        """Cross-field validation."""
        is_student_mentor = self.year is not None and self.year >= 2

        # Peer mentors must use their college email
        if is_student_mentor:
            domain = settings.COLLEGE_EMAIL_DOMAIN
            if domain and not self.email.endswith(f"@{domain}"):
                raise ValueError(
                    f"Peer mentors must use their college email (@{domain})."
                )

        # Graduated alumni must provide domain, title, and company
        if not is_student_mentor:
            missing = []
            if not self.domain or not self.domain.strip():
                missing.append("domain")
            if not self.title or not self.title.strip():
                missing.append("job title")
            if not self.company or not self.company.strip():
                missing.append("company")
            if missing:
                raise ValueError(
                    f"Graduated alumni must provide: {', '.join(missing)}. "
                    f"If you are a current student, please enter your year of study."
                )


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class DemoLoginRequest(BaseModel):
    role: Role


class UserOut(BaseModel):
    id: str
    name: str
    email: EmailStr
    role: Role
    # profile fields — may be null until the user fills them in
    bio: Optional[str] = None
    year: Optional[int] = None
    branch: Optional[str] = None
    avatar_color: Optional[str] = None
    skills: Optional[str] = None
    linkedin_url: Optional[str] = None
    campus_location: Optional[str] = None

    class Config:
        from_attributes = True


class ProfileUpdate(BaseModel):
    """Any role can update their own profile."""
    name: Optional[str] = Field(default=None, min_length=2)
    bio: Optional[str] = Field(default=None, max_length=1000)
    year: Optional[int] = Field(default=None, ge=1, le=6)
    branch: Optional[str] = Field(default=None, max_length=100)
    avatar_color: Optional[str] = Field(default=None, max_length=20)
    skills: Optional[str] = Field(default=None, max_length=300)
    linkedin_url: Optional[str] = Field(default=None, max_length=300)
    campus_location: Optional[str] = Field(default=None, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
