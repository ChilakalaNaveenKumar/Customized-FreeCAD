#include <gtest/gtest.h>
#include <Base/Placement.h>
#include <Base/ViewProj.h>

TEST(ViewProj, TestViewProjMatrix)
{
    Base::Matrix4D mat;
    Base::ViewProjMatrix proj(mat);

    Base::Vector3d vec(1, 2, 3);
    EXPECT_EQ(proj(vec), Base::Vector3d(1, 1.5, 2));
    EXPECT_EQ(proj.inverse(Base::Vector3d(1, 1.5, 2)), vec);
}

TEST(ViewProj, TestViewOrthoProjMatrix)
{
    Base::Matrix4D mat;
    Base::ViewOrthoProjMatrix proj(mat);

    Base::Vector3d vec(1, 2, 3);
    EXPECT_EQ(proj(vec), vec);
    EXPECT_EQ(proj.inverse(vec), vec);
}

namespace
{
Base::Matrix4D perspectiveMatrix()
{
    Base::Matrix4D mat;
    mat[2][2] = 2.0;
    mat[2][3] = 1.0;
    mat[3][2] = 1.0;
    mat[3][3] = 0.0;
    return mat;
}

void expectRoundTrip(Base::ViewProjMethod& proj, const Base::Vector3d& pnt)
{
    EXPECT_LT(Base::Distance(proj.inverse(proj(pnt)), pnt), 1e-9);
    Base::Vector3f pntf(1.0F, 2.0F, 3.0F);
    EXPECT_LT(Base::Distance(proj.inverse(proj(pntf)), pntf), 1e-5F);
}
}  // namespace

// PIT-P0143: inverse() undoes operator(), also with an input transform
TEST(ViewProj, inverseUndoesProjectionWithTransform)
{
    Base::Matrix4D trf
        = Base::Placement(Base::Vector3d(10, -5, 2), Base::Rotation(Base::Vector3d(0, 0, 1), 0.7))
              .toMatrix();
    Base::Matrix4D ortho;
    ortho.scale(2.0, 3.0, 4.0);
    const Base::Vector3d pnt(1, 2, 3);

    Base::ViewProjMatrix orthoProj(ortho);
    Base::ViewProjMatrix perspProj(perspectiveMatrix());
    // ViewOrthoProjMatrix takes a rigid (rotation + translation) matrix
    Base::ViewOrthoProjMatrix orthoOnly(
        Base::Placement(Base::Vector3d(1, 2, 3), Base::Rotation(Base::Vector3d(1, 0, 0), 0.3)).toMatrix()
    );
    for (Base::ViewProjMethod* proj :
         std::initializer_list<Base::ViewProjMethod*> {&orthoProj, &perspProj, &orthoOnly}) {
        expectRoundTrip(*proj, pnt);
        proj->setTransform(trf);
        expectRoundTrip(*proj, pnt);
    }

    Base::ViewOrthoProjMatrix transformed(Base::Matrix4D {});
    transformed.setTransform(trf);
    Base::Vector3d moved;
    trf.multVec(pnt, moved);
    EXPECT_LT(Base::Distance(transformed(pnt), moved), 1e-9);
}
